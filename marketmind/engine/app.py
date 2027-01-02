"""The engine: runs the feeds, finds setups, applies the gate, watches paper trades, and performs every change."""

from __future__ import annotations

import asyncio
import json
import logging
import multiprocessing
import os
import sqlite3
import time
from collections import deque
from collections.abc import Awaitable, Callable, Sequence
from concurrent.futures import ProcessPoolExecutor
from dataclasses import asdict, replace
from decimal import Decimal
from functools import cached_property
from pathlib import Path
from typing import Any

import httpx
import keyring

from marketmind.core import computer
from marketmind.core.clock import day_start, now_ms, utc_day
from marketmind.core.instruments import INSTRUMENTS, Instrument, gold_at_broker_costs, related
from marketmind.core.logs import write_crash_report
from marketmind.core.settings import Settings
from marketmind.core.types import TIMEFRAMES, Availability, Reading, Setup, Side, to_decimal
from marketmind.data import cftc, history, mt5_readonly
from marketmind.data.demo import DemoFeed
from marketmind.data.okx import OkxError, OkxFeed, OkxRest
from marketmind.data.recorder import FLUSH_MS, Recorder
from marketmind.engine import backup, challenge, insight, plan, shadow, store
from marketmind.engine.analysis import HIGHER, Analysis, analyse
from marketmind.engine.desk import Desk
from marketmind.engine.duties import LATE_FRAMES_MS, Duties
from marketmind.engine.market import MarketState
from marketmind.evidence.readings import View, combine, read_all
from marketmind.features.volatility import Series, to_series
from marketmind.ledger.ledger import LedgerBook, LedgerName
from marketmind.paper import broker as paper
from marketmind.research import batch, forecast, journal, prediction, three_way
from marketmind.risk.gate import GateInput, GateResult, evaluate
from marketmind.strategy.score import FRAMES
from marketmind.strategy.signals import GRID, STRATEGIES, Params, Signal

log = logging.getLogger("marketmind.engine")
SETUP_TIMEFRAMES = ("15m", "1h", "2h", "3h", "4h")
CHART_CANDLES = 1500
AUTO_WINDOW = 4
"""An automatic paper trade may start only in the first quarter of the candle after its signal."""
ZERO = Decimal(0)
WEEK_MS = 7 * 86_400_000
OFFLINE_GAP_MS = 60_000
BUSY_SECONDS = 0.5


class Engine:
    def __init__(self, folder: Path, online: bool = True) -> None:
        self.folder = folder
        folder.mkdir(parents=True, exist_ok=True)
        restored = backup.put_back(folder)
        self.db = store.connect(folder / "marketmind.db")
        self.market_db = sqlite3.connect(folder / "history.db", check_same_thread=False)
        self.market_db.executescript(history.SCHEMA)
        self.online = online
        self.settings = store.load_settings(self.db)
        self.ledger = LedgerBook(self.db)
        self.broker = paper.PaperBroker(self.db, self.ledger)
        self.states = {s: MarketState(i) for s, i in INSTRUMENTS.items()}
        self.apply_costs()
        self.recorder = Recorder(folder / "recordings")
        self.setups: dict[str, Setup] = {}
        self.walls: dict[str, list[dict[str, float | str | int]]] = {}
        self.checked: dict[int, int] = {}
        self.challenge_refusal: dict[str, Any] | None = None
        """The newest fresh signal the challenge account had to leave out, and why."""
        self.desk = Desk()
        self.cot: list[cftc.CotWeek] = []
        self.cot_error = ""
        self.ranges: dict[str, forecast.RangeModel] = {}
        self._range_now: dict[str, forecast.RangeForecast] = {}
        self.study_lines: dict[int, dict[str, Any]] = {}
        self.job: dict[str, Any] = {"running": False, "text": "", "error": ""}
        self.notices: deque[dict[str, Any]] = deque(maxlen=100)
        if restored:
            self.notice("info", restored)
        self.duties = Duties(self)
        self.claude_ts: int | None = None
        """When Claude last read something here."""
        self.heartbeat: dict[str, int] = {}
        self.faults: dict[str, str] = {}
        self.lag_ms = 0.0
        self.started_ts = now_ms()
        self._analysis: dict[tuple[str, str], tuple[int, Analysis | None]] = {}
        self._frames: dict[tuple[str, str], tuple[int, Series]] = {}
        self._plans: dict[tuple[str, str], tuple[Analysis, list[dict[str, Any]]]] = {}
        self._insight: dict[tuple[str, str], tuple[Analysis, insight.Insight]] = {}
        self._predictions: dict[str, tuple[Analysis, dict[str, Any] | None]] = {}
        self._seen_bar: dict[tuple[str, str], int] = {}
        self._tasks: dict[str, asyncio.Task[None]] = {}
        self._jobs: set[asyncio.Task[None]] = set()
        self._client: httpx.AsyncClient | None = None
        for name in LedgerName:
            if not self.ledger.verify(name):
                self.faults["ledger"] = f"The {name.value} records were changed outside the app."

    # --- life cycle --------------------------------------------------------------------------------
    async def start(self) -> None:
        self._client = httpx.AsyncClient(headers={"User-Agent": "marketmind"}, limits=httpx.Limits(max_connections=20))
        rest = OkxRest(self._client)
        demo = DemoFeed(self.states["DEMO-GOLD"])
        self._spawn("demo", demo.run)
        if self.online:
            for state in self.states.values():
                if state.inst.source == "okx":
                    history.recall(self.market_db, state, now_ms())
                    self._spawn(state.inst.symbol, OkxFeed(state, rest).run)
            self._spawn("cftc", self._cot_loop)
            self._spawn("news", lambda: self.desk.read_news(self._http(), lambda: self.settings.read_news))
            self._spawn("binance", lambda: self.desk.read_binance(self._http()))
            self._spawn("forecast", self._forecast_loop)
        self.restart_mt5()
        self._spawn("engine", self._loop)
        self._spawn("jobs", self.duties.keep)

    async def stop(self) -> None:
        tasks = [*self._tasks.values(), *self._jobs]
        for t in tasks:
            t.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        await self.duties.stop()
        if self._client:
            await self._client.aclose()
        self.recorder.flush(now_ms())
        self._save_checked()
        self._remember_bars()
        self.db.close()
        self.market_db.close()

    def _spawn(self, name: str, run: Callable[[], Awaitable[None]]) -> None:
        async def guarded() -> None:
            delay = 1
            while True:
                # A restarted part must run for 30 seconds before the gate trusts it again.
                healthy = asyncio.get_running_loop().call_later(30, self.faults.pop, name, None)
                try:
                    await run()
                    return
                except asyncio.CancelledError:
                    raise
                except Exception as error:
                    healthy.cancel()
                    self.faults[name] = f"The {name} part stopped and is restarting."
                    log.exception("%s crashed", name)
                    write_crash_report(self.folder / "crashes", name, error)
                    await asyncio.sleep(delay)
                    delay = min(delay * 2, 60)

        old = self._tasks.pop(name, None)
        if old:
            old.cancel()
        self._tasks[name] = asyncio.create_task(guarded(), name=name)

    def apply_costs(self) -> None:
        """Gold from OKX can be judged and paper traded at a typical broker's costs instead of OKX's own."""
        broker = self.settings.gold_costs == "broker"
        self.states["XAU-PERP"].inst = gold_at_broker_costs() if broker else INSTRUMENTS["XAU-PERP"]

    def restart_mt5(self) -> None:
        old = self._tasks.pop("mt5", None)
        if old:
            old.cancel()
        s = self.settings
        state = self.states["XAUUSD"] = MarketState(INSTRUMENTS["XAUUSD"])
        self._seen_bar = {k: v for k, v in self._seen_bar.items() if k[0] != "XAUUSD"}
        if not s.mt5_enabled or s.mt5_login is None:
            state.message = "MT5 is not connected. You can connect it under Connections (Windows only)."
            return
        state.message = "Connecting to MT5."
        self._spawn("mt5", mt5_readonly.Mt5Feed(state, s.mt5_login, s.mt5_server, s.mt5_symbol, self.keep_trades).run)

    async def _loop(self) -> None:
        while True:
            started = asyncio.get_running_loop().time()
            self.tick(now_ms())
            spent = asyncio.get_running_loop().time() - started
            self.lag_ms = 0.9 * self.lag_ms + 100 * spent
            await asyncio.sleep(max(0.02, 0.25 - spent))

    async def _cot_loop(self) -> None:
        while True:
            try:
                self.cot = await cftc.fetch(self._http())
                self.cot_error = ""
                wait = 6 * 3600
            except (httpx.HTTPError, ValueError, KeyError) as error:
                self.cot_error = "The weekly report could not be downloaded. Trying again."
                log.warning("cftc: %s: %s", type(error).__name__, error)
                wait = 120
            await asyncio.sleep(wait)

    def _http(self) -> httpx.AsyncClient:
        if self._client is None:
            raise RuntimeError("engine not started")
        return self._client

    # --- every quarter second -------------------------------------------------------------------------
    def tick(self, now: int) -> None:
        second = now // 1000 != self.heartbeat.get("engine", 0) // 1000
        for symbol, state in self.states.items():
            if second:
                state.add_heat(now)
                self.walls[symbol] = state.walls.observe(state.book, now)
                if self.settings.record_market_data and not state.inst.simulated and state.book.usable:
                    self.recorder.sample(state, now)
            self._find_setups(state, now)
        if second:
            self.duties.issue_forecasts(now)
            if self.settings.auto_paper:
                self._auto_trade(now)
            if self.settings.challenge_on and challenge.current(self.db):
                self._auto_trade(now, for_challenge=True)
        self._watch_trades(now)
        self._watch_alerts(now)
        self.setups = {k: s for k, s in self.setups.items() if now < s.expires_ts}
        if now - self.recorder.last_flush > FLUSH_MS:
            self.recorder.flush(now)
            self.recorder.last_flush = now
            self._save_checked()
            self._remember_bars()
        self.heartbeat["engine"] = now

    def analysis(self, symbol: str, timeframe: str) -> Analysis | None:
        state = self.states[symbol]
        bars = state.closed_bars(timeframe)[-CHART_CANDLES:]
        if not bars:
            return None
        key = (symbol, timeframe)
        cached = self._analysis.get(key)
        frames = {name: s for name in FRAMES if (s := self._frame(symbol, name)) is not None}
        ends = tuple((name, len(s), int(s.ts[-1])) for name, s in frames.items())
        # Another timeframe may close long before this one, but only what was known when this candle closed counts.
        known = tuple(e for e in ends if e[2] + TIMEFRAMES[e[0]] <= bars[-1].ts + TIMEFRAMES[timeframe])
        stamp = hash((len(bars), bars[0].ts, bars[-1], known, state.inst.costs))
        if cached and cached[0] == stamp:
            return cached[1]
        result = analyse(bars, timeframe, frames, state.inst.costs)
        self._analysis[key] = (stamp, result)
        return result

    @cached_property
    def computer(self) -> dict[str, Any]:
        return computer.look(self.folder)

    def voting(self, symbol: str) -> tuple[str, ...]:
        return tuple(f for f in FRAMES if self.states[symbol].bars.get(f))

    def frame_until(self, symbol: str, timeframe: str, until: int) -> Series | None:
        """The candles of a voting timeframe that had closed by an earlier moment."""
        step = TIMEFRAMES[timeframe]
        rows = [b for b in self.states[symbol].closed_bars(timeframe) if b.ts + step <= until]
        return to_series(rows) if rows else None

    def _frame(self, symbol: str, timeframe: str) -> Series | None:
        """The closed candles of one voting timeframe, read again only when a new one closed."""
        rows = self.states[symbol].bars.get(timeframe)
        if not rows:
            return None
        last = next((b for b in reversed(rows) if b.closed), None)
        if last is None:
            return None
        stamp = hash((rows[0].ts, len(rows) - (not rows[-1].closed), last))
        kept = self._frames.get((symbol, timeframe))
        if kept is None or kept[0] != stamp:
            kept = self._frames[symbol, timeframe] = (stamp, to_series(rows))
        return kept[1]

    def plans(self, symbol: str, timeframe: str) -> list[dict[str, Any]]:
        """Worked out once per closed candle."""
        a = self.analysis(symbol, timeframe)
        if a is None:
            return []
        known = self._plans.get((symbol, timeframe))
        if known is None or known[0] is not a:
            known = self._plans[symbol, timeframe] = (a, plan.plans(a, self.states[symbol].inst))
        return known[1]

    def insight(self, symbol: str, timeframe: str) -> insight.Insight | None:
        """All indicators on one chart, worked out once per closed candle."""
        a = self.analysis(symbol, timeframe)
        if a is None:
            return None
        known = self._insight.get((symbol, timeframe))
        if known is None or known[0] is not a:
            known = self._insight[symbol, timeframe] = (a, insight.look(a, self.states[symbol].inst))
        return known[1]

    def prediction(self, symbol: str) -> dict[str, Any] | None:
        """Where price should stay in the next hours, worked out once per closed 1-hour candle."""
        a = self.analysis(symbol, "1h")
        if a is None or self.states[symbol].inst.simulated:
            return None
        known = self._predictions.get(symbol)
        if known is None or known[0] is not a:
            market = three_way.market_of(symbol)
            known = self._predictions[symbol] = (a, prediction.predict(a.context.s, a.context.frames, market))
        return known[1]

    def _find_setups(self, state: MarketState, now: int) -> None:
        symbol, started = state.inst.symbol, time.monotonic()
        for timeframe in SETUP_TIMEFRAMES:
            rows = state.bars.get(timeframe)
            if not rows:
                continue
            last = next((b for b in reversed(rows) if b.closed), None)
            key = (symbol, timeframe)
            if last is None or self._seen_bar.get(key) == last.ts:
                continue
            if state.bars_status(timeframe, now)[0] is not Availability.VERIFIED:
                continue
            end = last.ts + TIMEFRAMES[timeframe]
            if now < end + LATE_FRAMES_MS and not all(state.frame_ready(f, end) for f in FRAMES if state.bars.get(f)):
                continue
            if time.monotonic() - started > BUSY_SECONDS:
                # Many candles close together. The rest follow a quarter second later, so stops are watched in between.
                return
            self._seen_bar[key] = last.ts
            a = self.analysis(symbol, timeframe)
            if a is None:
                continue
            if not state.inst.simulated:
                shadow.follow(self.db, symbol, timeframe, a.context, state.inst.costs)
            for strategy in STRATEGIES.values():
                if timeframe not in strategy.timeframes:
                    continue
                for sig in strategy.signals(a.context, Params())[-1:]:
                    if sig.index == len(a.context.s) - 1:
                        self._add_setup(state.inst, timeframe, strategy.id, sig, a, end)

    def _add_setup(self, inst: Instrument, timeframe: str, strategy: str, sig: Signal, a: Analysis, ts: int) -> None:
        entry = float(a.context.s.close[-1])
        reach = abs(entry - sig.stop) * (sig.reward if sig.side is Side.LONG else -sig.reward)
        setup = Setup(
            f"{inst.symbol}-{timeframe}-{strategy}-{ts}", inst.symbol, timeframe, strategy, sig.side, ts,
            ts + TIMEFRAMES[timeframe], entry, round(float(sig.stop), inst.decimals + 1),
            None if sig.trail else round(float(entry + reach), inst.decimals + 1), sig.reason, sig.trail,
            sig.half, sig.score,
        )  # fmt: skip
        if setup.id not in self.setups:
            self.setups[setup.id] = setup
            log.info("setup found", extra={"cid": setup.id})
            if not inst.simulated:
                first = self.judge(setup, now_ms()).primary
                blocker = (first.code, first.message) if first else ("", "Allowed")
                shadow.write(self.db, setup, sig.reward, shadow.market_now(a.context), inst.costs.name, blocker)
            self.notice("info", f"New {timeframe} setup on {inst.name}. {sig.reason}")

    # --- the gate -------------------------------------------------------------------------------------
    def account(self, ledger: LedgerName, now: int) -> dict[str, Decimal]:
        balance = self.ledger.balance(ledger)
        trades = self.broker.open_trades(ledger)
        open_pnl = ZERO
        for t in trades:
            state = self.states[t.symbol]
            if state.quote:
                open_pnl += paper.floating(t, state.quote, now, state.inst)
        return {
            "balance": balance,
            "floating": open_pnl,
            "equity": balance + open_pnl,
            "day_start": balance - self.ledger.trading_result_since(ledger, day_start(now)),
            "week_start": balance - self.ledger.trading_result_since(ledger, now - WEEK_MS),
            "peak": max(balance + open_pnl, balance + self.ledger.fall_since(ledger, self.settings.drawdown_from_ts)),
            "open_risk": sum((t.open_risk for t in trades), ZERO),
            "open_trades": Decimal(len(trades)),
        }

    def system_errors(self, now: int) -> tuple[str, ...]:
        beat = self.heartbeat.get("engine", 0)
        slow = ("The engine is not keeping up.",) if now - beat > 5000 else ()
        return (*self.faults.values(), *slow)

    def limits_for(self, ledger: LedgerName) -> Settings:
        """The challenge account has its own risk per trade, and room for exactly one such trade at least.

        Without that room a linked-market limit of 1% would refuse every trade that risks 2%. All other limits are shared.
        """
        if ledger is not LedgerName.CHALLENGE:
            return self.settings
        s, risk = self.settings, self.settings.challenge_risk_pct
        return s.model_copy(
            update={
                "risk_per_trade_pct": risk,
                "max_group_risk_pct": max(s.max_group_risk_pct, risk),
                "max_open_risk_pct": max(s.max_open_risk_pct, risk),
            }
        )

    def judge(self, setup: Setup, now: int, ledger: LedgerName | None = None) -> GateResult:
        state = self.states[setup.symbol]
        ledger = ledger or paper.ledger_for(state.inst)
        account = self.account(ledger, now)
        same_way, linked_risk = self._related(setup, ledger)
        bars_status, note = state.bars_status(setup.timeframe, now)
        own = [(r["ts"], r["name"]) for r in self.db.execute("SELECT ts, name FROM events")]
        events = tuple(sorted(own + self.desk.news.big()))
        return evaluate(
            GateInput(
                now=now, inst=state.inst, settings=self.limits_for(ledger), system_errors=self.system_errors(now),
                quote=state.quote if state.connected else None,
                bars_ok=bars_status is Availability.VERIFIED, bars_note=note,
                book_ok=state.book.usable, side=setup.side,
                stop=to_decimal(setup.stop),
                target=None if setup.target is None else to_decimal(setup.target), expires_ts=setup.expires_ts,
                equity=account["equity"], day_start_equity=account["day_start"],
                week_start_equity=account["week_start"], open_risk=account["open_risk"],
                open_trades=int(account["open_trades"]), peak_equity=account["peak"],
                related_trade=same_way, related_risk=linked_risk, events=events,
                calendar_read=self.desk.news.covers(now),
            )
        )  # fmt: skip

    def _related(self, setup: Setup, ledger: LedgerName) -> tuple[str, Decimal]:
        """Another market that moves with this one and has a trade the same way, and what all linked trades still risk."""
        mine, name, risk = self.states[setup.symbol].inst, "", ZERO
        for t in self.broker.open_trades(ledger):
            other = self.states[t.symbol].inst
            if t.symbol == setup.symbol:
                risk += t.open_risk
            elif related(mine, other):
                risk += t.open_risk
                name = name or (other.name if t.side is setup.side else "")
        return name, risk

    def readings(self, symbol: str, timeframe: str, now: int) -> list[Reading]:
        higher = HIGHER.get(timeframe)
        return read_all(
            View(
                self.states[symbol], timeframe, now, self.analysis(symbol, timeframe),
                self.analysis(symbol, higher) if higher else None, self.cot, self.cot_error, self.walls.get(symbol, []),
            )
        )  # fmt: skip

    def open_paper_trade(self, setup: Setup, now: int, ledger: LedgerName | None = None) -> int:
        """The gate runs again at this exact moment. An earlier green light on screen counts for nothing."""
        result = self.judge(setup, now, ledger)
        inst = self.states[setup.symbol].inst
        readings = self.readings(setup.symbol, setup.timeframe, now)
        evidence = {"groups": combine(readings), "readings": [asdict(r) for r in readings]}
        hold = paper.MAX_HOLD_BARS * TIMEFRAMES[setup.timeframe]
        trade_id = self.broker.open(setup, result, inst, now, hold, evidence, ledger or paper.ledger_for(inst))
        self.checked[trade_id] = now
        return trade_id

    def taken(self, setup: Setup, ledger: LedgerName | None = None) -> bool:
        """An idea holds one trade per market at a time, whatever the candle length, as in the tests."""
        return bool(
            self.db.execute(
                "SELECT 1 FROM trades WHERE ledger=? AND symbol=? AND strategy=? "
                "AND ((timeframe=? AND opened_ts>=?) OR status='OPEN')",
                (
                    (ledger or paper.ledger_for(self.states[setup.symbol].inst)).value,
                    setup.symbol,
                    setup.strategy,
                    setup.timeframe,
                    setup.created_ts,
                ),
            ).fetchone()
        )

    def late(self, setup: Setup, now: int) -> bool:
        """The tests enter as soon as the candle closes. Much later it is a different trade, so the app no longer takes it."""
        return now - setup.created_ts > TIMEFRAMES[setup.timeframe] // AUTO_WINDOW

    def _auto_trade(self, now: int, for_challenge: bool = False) -> None:
        """Takes allowed setups of the chosen idea, where it passed the long check, one per market like in the tests."""
        for setup in sorted(self.setups.values(), key=lambda s: (s.created_ts, TIMEFRAMES[s.timeframe])):
            if setup.strategy != self.settings.auto_idea or not plan.earned(setup.strategy, self.states[setup.symbol].inst):
                continue
            ledger = paper.ledger_for(self.states[setup.symbol].inst)
            if for_challenge:
                if ledger is not LedgerName.PAPER:
                    continue
                ledger = LedgerName.CHALLENGE
            if self.late(setup, now) or self.taken(setup, ledger) or self._sideways(setup):
                continue
            first = self.judge(setup, now, ledger).primary
            if for_challenge:
                self.challenge_refusal = None if first is None else {
                    "ts": now, "what": f"{self.states[setup.symbol].inst.name}, {setup.timeframe}", "text": first.message,
                }  # fmt: skip
            if first is not None:
                continue
            self.db.execute("BEGIN IMMEDIATE")
            try:
                trade_id = self.open_paper_trade(setup, now, ledger)
                self.db.execute("COMMIT")
            except BaseException:
                self.db.execute("ROLLBACK")
                raise
            name = self.states[setup.symbol].inst.name
            kind = "Challenge" if ledger is LedgerName.CHALLENGE else "Paper"
            self.notice("info", f"{kind} trade {trade_id} opened by itself: {STRATEGIES[setup.strategy].name}, {name}.")

    def _sideways(self, setup: Setup) -> bool:
        """The stricter Smart breakout. It is off until its forward test has passed and the owner turns it on."""
        if not self.settings.skip_range or setup.strategy != "smart_breakout":
            return False
        row = self.db.execute("SELECT market FROM signals WHERE id = ?", (setup.id,)).fetchone()
        return row is not None and row["market"] == shadow.RANGE

    # --- open trades and alerts ------------------------------------------------------------------------
    def _watch_trades(self, now: int) -> None:
        for stored in self.broker.open_trades():
            state = self.states[stored.symbol]
            t = replace(stored, checked_ts=max(stored.checked_ts, self.checked.get(stored.id, 0)))
            quote = state.quote
            if quote is None or now - quote.ts > 15_000:
                continue
            if now - t.checked_ts > OFFLINE_GAP_MS:
                caught = self._catch_up(t, state, now)
                if caught is None:
                    continue
                t = caught
            elif t.trail:
                for moved in self._moves(t):
                    t = moved
                self._save_stop(stored, t, state.inst)
            hit = paper.check_quote(t, quote, state.inst)
            if hit is None and now >= t.expires_ts:
                price = quote.bid if t.is_long else quote.ask
                slip = state.inst.costs.slippage
                hit = (price - slip if t.is_long else price + slip), "TIME"
            if hit and hit[1] == "HALF":
                self._half(t, hit[0], now, state.inst)
                self.checked[t.id] = now
            elif hit:
                self._close(t, *hit, now, state.inst)
            else:
                self.checked[t.id] = now

    def _moves(self, t: paper.PaperTrade) -> list[paper.PaperTrade]:
        """A moving stop: the trade after each candle of its own timeframe that has closed since the last move."""
        out: list[paper.PaperTrade] = []
        rows = self.states[t.symbol].bars.get(t.timeframe, []) if t.trail else []
        last = next((b for b in reversed(rows) if b.closed), None)
        if last is None or last.ts < t.moved_ts:
            return out
        a = self.analysis(t.symbol, t.timeframe)
        if a:
            step, s = TIMEFRAMES[t.timeframe], a.context.s
            known = dict(zip(s.ts.tolist(), a.context.v.atr.tolist(), strict=True))
            for b in (x for x in rows if x.closed):
                atr = known.get(b.ts, 0.0)
                # The candle of the signal itself set the first stop, so following starts with the next one.
                if b.ts >= t.moved_ts and atr > 0:
                    t = paper.follow(t, b, step, atr, self.states[t.symbol].inst.decimals)
                    out.append(t)
        return out

    def _save_stop(self, before: paper.PaperTrade, t: paper.PaperTrade, inst: Instrument) -> None:
        if t.moved_ts == before.moved_ts:
            return
        self.broker.move_stop(t)
        if t.stop != before.stop:
            self.notice("info", f"Paper trade {t.id} on {inst.name}: the stop moved to {t.stop:.{inst.decimals}f}.")

    def _catch_up(self, t: paper.PaperTrade, state: MarketState, now: int) -> paper.PaperTrade | None:
        """After a pause, replay the missed candles first. Returns the trade when it is safe to go on with live prices."""
        stored = t
        for step_name, step in TIMEFRAMES.items():
            rows = state.closed_bars(step_name)
            if rows and rows[0].ts <= t.checked_ts:
                if now > rows[-1].ts + 2 * step + 5000 and state.inst.kind != "cfd":
                    return None
                # A moving stop moves between the missed candles, exactly when it would have moved live.
                for later in [*self._moves(t), None]:
                    until = later.moved_ts if later else now
                    past = [b for b in rows if b.ts + step <= until]
                    hit = paper.check_bars(t, past, step, state.inst)
                    if hit and hit[1] == "HALF":
                        t = self._half(t, hit[0], hit[2], state.inst)
                        hit = paper.check_bars(t, past, step, state.inst)
                    if hit:
                        self._close(t, *hit, state.inst)
                        return None
                    if later:
                        stop = max(t.stop, later.stop) if t.is_long else min(t.stop, later.stop)
                        t = replace(
                            t, stop=stop, best=later.best, moved_ts=later.moved_ts, checked_ts=max(t.checked_ts, until)
                        )
                self._save_stop(stored, t, state.inst)
                return t
        return None

    def _half(self, t: paper.PaperTrade, price: Decimal, ts: int, inst: Instrument) -> paper.PaperTrade:
        self.db.execute("BEGIN IMMEDIATE")
        try:
            done = self.broker.take_half(t, price, ts, inst)
            self.db.execute("COMMIT")
        except BaseException:
            self.db.execute("ROLLBACK")
            raise
        won = done.banked_gross - done.banked_costs
        sold = f"half was sold for {won:+.2f} USD and" if done.units != t.units else "the size is too small to split, so only"
        self.notice("info", f"Paper trade {t.id} on {inst.name}: {sold} the stop moved to the entry.")
        return done

    def _close(self, t: paper.PaperTrade, price: Decimal, reason: str, ts: int, inst: Instrument) -> None:
        self.db.execute("BEGIN IMMEDIATE")
        try:
            net = self.broker.close(t, price, reason, ts, inst)
            self.db.execute("COMMIT")
        except BaseException:
            self.db.execute("ROLLBACK")
            raise
        self.checked.pop(t.id, None)
        words = {"STOP": "hit its stop", "TARGET": "hit its target", "TIME": "reached its time limit"}
        self.notice("info", f"Paper trade {t.id} {words.get(reason, 'was closed')}. Result {net:+.2f} USD.")
        self.settle_challenge(t.ledger, ts)

    def settle_challenge(self, ledger: LedgerName, now: int) -> None:
        if ledger is LedgerName.CHALLENGE:
            line = challenge.settle(self.db, self.ledger, len(self.broker.open_trades(ledger)), now)
            if line:
                self.notice("alert", line)

    def _save_checked(self) -> None:
        self.db.executemany(
            "UPDATE trades SET checked_ts = ? WHERE id = ? AND status = 'OPEN'",
            [(ts, i) for i, ts in self.checked.items()],
        )

    def _remember_bars(self) -> None:
        """So the next start can show charts at once, and only has to fetch what came after."""
        for state in self.states.values():
            if state.inst.source == "okx":
                history.remember(self.market_db, state)
        self.market_db.commit()

    def _watch_alerts(self, now: int) -> None:
        for r in self.db.execute("SELECT * FROM alerts WHERE fired_ts IS NULL").fetchall():
            quote = self.states[r["symbol"]].quote
            if quote is None or now - quote.ts > 15_000:
                continue
            level = Decimal(r["price"])
            if quote.mid >= level if r["above"] else quote.mid <= level:
                self.db.execute("UPDATE alerts SET fired_ts = ? WHERE id = ?", (now, r["id"]))
                word = "above" if r["above"] else "below"
                self.notice("alert", f"{self.states[r['symbol']].inst.name} is {word} {level}.")

    def notice(self, kind: str, text: str) -> None:
        self.notices.append(
            {"id": f"{now_ms()}-{len(self.notices)}-{hash(text) & 0xFFFF}", "ts": now_ms(), "kind": kind, "text": text}
        )

    # --- research ------------------------------------------------------------------------------------
    def start_job(self, run: Callable[[], Awaitable[None]], text: str) -> None:
        if self.job["running"]:
            raise ValueError("Something is already running. Wait for it to finish.")
        self.job = {"running": True, "text": text, "error": ""}

        async def guarded() -> None:
            try:
                await run()
                self.job = {"running": False, "text": "Finished.", "error": ""}
            except asyncio.CancelledError:
                raise
            except Exception as error:
                log.exception("job failed")
                shown = isinstance(error, ValueError)
                message = (
                    str(error) if shown else f"It did not finish ({type(error).__name__}). Check your internet and try again."
                )
                self.job = {"running": False, "text": "", "error": message}

        task = asyncio.create_task(guarded())
        self._jobs.add(task)
        task.add_done_callback(self._jobs.discard)

    async def download_history(self, symbol: str) -> None:
        def progress(text: str) -> None:
            self.job["text"] = text

        venue = INSTRUMENTS[symbol].venue_symbol
        await history.download(OkxRest(self._http()), self.market_db, symbol, venue, now_ms(), progress)
        await self.refresh_forecast(symbol)

    async def refresh_forecast(self, symbol: str) -> None:
        live = {b.ts: b for b in self.states[symbol].closed_bars("15m")}

        def work() -> forecast.RangeModel | None:
            rows = {b.ts: b for b in history.load(self.market_db, symbol)} | live
            return forecast.fit([rows[t] for t in sorted(rows)])

        model = await asyncio.to_thread(work)
        if model:
            self.ranges[symbol] = model
            self._range_now.pop(symbol, None)

    async def _forecast_loop(self) -> None:
        """Once a day, tops up any history the owner has downloaded and prepares the new day's range."""
        while True:
            for symbol in (s for s, state in self.states.items() if state.inst.source == "okx"):
                now = now_ms()
                due = self.current_forecast(symbol, now) is None and not self.job["running"]
                if due and history.stored(self.market_db, symbol)[0]:
                    try:
                        venue = INSTRUMENTS[symbol].venue_symbol
                        await history.download(OkxRest(self._http()), self.market_db, symbol, venue, now, lambda _: None)
                        await self.refresh_forecast(symbol)
                    except (httpx.HTTPError, OkxError, ValueError, KeyError) as error:
                        log.warning("daily history %s: %s: %s", symbol, type(error).__name__, error)
            await asyncio.sleep(120)

    def current_forecast(self, symbol: str, now: int) -> dict[str, Any] | None:
        """Today's range, corrected each time a 15-minute candle closes."""
        model = self.ranges.get(symbol)
        if model is None or utc_day(model.for_day) != utc_day(now):
            return None
        last = self._range_now.get(symbol)
        today = [b for b in self.states[symbol].bars.get("15m", [])[-forecast.BARS_PER_DAY - 1 :] if b.closed]
        today = [b for b in today if b.ts >= model.for_day]
        if last is None or last.for_day != model.for_day or last.bars_seen != min(len(today), forecast.BARS_PER_DAY - 1):
            last = self._range_now[symbol] = model.update(today)
        return last.to_dict()

    async def run_study(self, symbol: str, strategy: str, timeframe: str, cost_symbol: str) -> None:
        await self._study_all([(symbol, strategy, timeframe, cost_symbol)], skip_done=False)

    async def _checked_history(self, symbol: str) -> history.DataCheck:
        checked = await asyncio.to_thread(lambda: history.check(history.load(self.market_db, symbol)))
        if not checked.usable:
            raise ValueError(checked.summary)
        return checked

    async def run_all_studies(self) -> None:
        """Every idea, candle length and market with downloaded history. Tests already done on this exact data are skipped."""
        okx = [s for s, state in self.states.items() if state.inst.source == "okx"]
        ready = [s for s in okx if history.stored(self.market_db, s)[0]]
        if not ready:
            raise ValueError("Download the history of at least one market first.")
        todo = [
            (symbol, strategy, timeframe, costs)
            for symbol in ready
            for costs in ((symbol, "XAUUSD") if INSTRUMENTS[symbol].is_gold else (symbol,))
            for strategy in STRATEGIES
            for timeframe in STRATEGIES[strategy].timeframes
        ]
        await self._study_all(todo, skip_done=True)

    async def _study_all(self, wanted: list[tuple[str, str, str, str]], skip_done: bool) -> None:
        data = {s: await self._checked_history(s) for s in dict.fromkeys(p[0] for p in wanted)}
        done = {
            tuple(r)
            for r in self.db.execute("SELECT symbol, strategy, timeframe, cost_profile, fingerprint FROM research").fetchall()
        }
        todo = [p for p in wanted if not (skip_done and (*p, data[p[0]].fingerprint) in done)]
        # Every test in this batch is held against all the others too, so the order they finish in changes nothing.
        planned = {p: len(STRATEGIES[p[1]].choices) + 3 * len(GRID) for p in todo}
        earlier = self.tries([f"|{'|'.join(p)}|" for p in todo])
        groups: dict[tuple[str, str], list[batch.Test]] = {}
        for p in todo:
            past = earlier + sum(planned.values()) - planned[p]
            groups.setdefault((p[0], p[2]), []).append(batch.Test(*p, past))
        finished = 0

        async def run(pool: ProcessPoolExecutor, tests: list[batch.Test]) -> None:
            nonlocal finished
            symbol = tests[0].symbol
            work = (self.folder / "history.db", data[symbol].last_ts, tests)
            bodies = await asyncio.get_running_loop().run_in_executor(pool, batch.run_group, *work)
            for test, body in zip(tests, bodies, strict=True):
                self._save_study(test, body, data[symbol])
            finished += len(tests)
            self.job["text"] = f"Finished {finished} of {len(todo)} tests"

        self.job["text"] = f"Running {len(todo)} tests"
        workers = max(1, min(4, (os.cpu_count() or 2) - 1, len(groups)))
        # Longest first: short candles take the most time.
        order = sorted(groups.values(), key=lambda g: TIMEFRAMES[g[0].timeframe])
        with ProcessPoolExecutor(workers, mp_context=multiprocessing.get_context("spawn")) as pool:
            try:
                await asyncio.gather(*(run(pool, g) for g in order))
            except BaseException:
                pool.shutdown(wait=False, cancel_futures=True)
                raise

    def tries(self, leave_out: Sequence[str] = ()) -> int:
        """Versions tried so far. One tried again on newer data is still the same version, so it counts once."""
        rows = self.db.execute("SELECT DISTINCT substr(key, instr(key, '|')) FROM trials").fetchall()
        return sum(not r[0].startswith(tuple(leave_out)) for r in rows)

    def _save_study(self, test: batch.Test, body: dict[str, Any], checked: history.DataCheck) -> None:
        name = (test.symbol, test.strategy, test.timeframe, test.cost_symbol)
        key = f"{checked.fingerprint}|{'|'.join(name)}|"
        body["data"] = checked.to_dict()
        trials = body.pop("new_trials")
        self.db.execute("BEGIN IMMEDIATE")
        try:
            self.db.executemany(
                "INSERT OR IGNORE INTO trials(key, sharpe) VALUES (?, ?)",
                [(f"{key}{i}", x) for i, x in enumerate(trials)],
            )
            self.db.execute(
                "INSERT INTO research(ts, symbol, strategy, timeframe, cost_profile, fingerprint, body) "
                "VALUES (?,?,?,?,?,?,?)",
                (now_ms(), *name, checked.fingerprint, json.dumps(body)),
            )
            self.db.execute("COMMIT")
        except BaseException:
            self.db.execute("ROLLBACK")
            raise

    # --- the owner's own trades -------------------------------------------------------------------------
    def import_trades(self, body: bytes) -> dict[str, int]:
        """Adds the trades of an exported file. The same trade in two files is kept once. The file itself is not kept."""
        rows, left_out = journal.parse(body)
        return {"found": len(rows), "added": self.keep_trades(rows), "left_out": left_out}

    def keep_trades(self, rows: Sequence[journal.OwnTrade]) -> int:
        before = self.db.total_changes
        self.db.execute("BEGIN IMMEDIATE")
        try:
            self.db.executemany(
                "INSERT OR IGNORE INTO own_trades VALUES (?,?,?,?,?,?,?,?,?,?)",
                [(t.id, t.opened, t.closed, t.symbol, t.side, t.size, t.entry, t.exit, t.stop, t.net) for t in rows],
            )
            added = self.db.total_changes - before
            self.db.execute("COMMIT")
        except BaseException:
            self.db.execute("ROLLBACK")
            raise
        return added

    def own_trades(self) -> list[journal.OwnTrade]:
        found = self.db.execute("SELECT * FROM own_trades ORDER BY closed, id")
        return [journal.OwnTrade(*tuple(r)[1:]) for r in found]

    @staticmethod
    def save_mt5_password(login: int, password: str) -> None:
        keyring.set_password(mt5_readonly.SERVICE, str(login), password)
