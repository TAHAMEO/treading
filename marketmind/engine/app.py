"""The engine: runs the feeds, finds setups, applies the gate, watches paper trades, and performs every change."""

from __future__ import annotations

import asyncio
import json
import logging
import sqlite3
from collections import deque
from collections.abc import Awaitable, Callable
from dataclasses import asdict, replace
from decimal import Decimal
from pathlib import Path
from typing import Any

import httpx
import keyring

from marketmind.core.clock import day_start, now_ms, utc_day
from marketmind.core.instruments import INSTRUMENTS, Instrument
from marketmind.core.logs import write_crash_report
from marketmind.core.types import TIMEFRAMES, Availability, Bar, Reading, Setup, Side, to_decimal
from marketmind.data import cftc, history, mt5_readonly
from marketmind.data.demo import DemoFeed
from marketmind.data.okx import OkxError, OkxFeed, OkxRest
from marketmind.data.recorder import FLUSH_MS, Recorder
from marketmind.engine import store
from marketmind.engine.analysis import HIGHER, Analysis, analyse
from marketmind.engine.market import MarketState
from marketmind.evidence.readings import View, combine, read_all
from marketmind.ledger.ledger import LedgerBook, LedgerName
from marketmind.paper import broker as paper
from marketmind.research import backtest, forecast
from marketmind.risk.gate import GateInput, GateResult, evaluate
from marketmind.strategy.signals import STRATEGIES, Params, Signal

log = logging.getLogger("marketmind.engine")
SETUP_TIMEFRAMES = ("15m", "1h", "4h")
STUDY_TIMEFRAMES = SETUP_TIMEFRAMES
ZERO = Decimal(0)
OFFLINE_GAP_MS = 60_000


class Engine:
    def __init__(self, folder: Path, online: bool = True) -> None:
        self.folder = folder
        folder.mkdir(parents=True, exist_ok=True)
        self.db = store.connect(folder / "marketmind.db")
        self.market_db = sqlite3.connect(folder / "history.db", check_same_thread=False)
        self.market_db.executescript(history.SCHEMA)
        self.online = online
        self.settings = store.load_settings(self.db)
        self.ledger = LedgerBook(self.db)
        self.broker = paper.PaperBroker(self.db, self.ledger)
        self.states = {s: MarketState(i) for s, i in INSTRUMENTS.items()}
        self.recorder = Recorder(folder / "recordings")
        self.setups: dict[str, Setup] = {}
        self.walls: dict[str, list[dict[str, float | str | int]]] = {}
        self.checked: dict[int, int] = {}
        self.cot: list[cftc.CotWeek] = []
        self.cot_error = ""
        self.ranges: dict[str, forecast.RangeModel] = {}
        self._range_now: dict[str, forecast.RangeForecast] = {}
        self.study_lines: dict[int, dict[str, Any]] = {}
        self.job: dict[str, Any] = {"running": False, "text": "", "error": ""}
        self.notices: deque[dict[str, Any]] = deque(maxlen=100)
        self.heartbeat: dict[str, int] = {}
        self.faults: dict[str, str] = {}
        self.lag_ms = 0.0
        self.started_ts = now_ms()
        self._analysis: dict[tuple[str, str], tuple[int, Analysis | None]] = {}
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
                    self._spawn(state.inst.symbol, OkxFeed(state, rest).run)
            self._spawn("cftc", self._cot_loop)
            self._spawn("forecast", self._forecast_loop)
        self.restart_mt5()
        self._spawn("engine", self._loop)

    async def stop(self) -> None:
        tasks = [*self._tasks.values(), *self._jobs]
        for t in tasks:
            t.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        if self._client:
            await self._client.aclose()
        self.recorder.flush(now_ms())
        self._save_checked()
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

    def restart_mt5(self) -> None:
        old = self._tasks.pop("mt5", None)
        if old:
            old.cancel()
        s = self.settings
        state = self.states["XAUUSD"] = MarketState(INSTRUMENTS["XAUUSD"])
        self._seen_bar = {k: v for k, v in self._seen_bar.items() if k[0] != "XAUUSD"}
        if not s.mt5_enabled or s.mt5_login is None:
            state.message = "MT5 is not connected. You can connect it in Settings (Windows only)."
            return
        state.message = "Connecting to MT5."
        self._spawn("mt5", mt5_readonly.Mt5Feed(state, s.mt5_login, s.mt5_server, s.mt5_symbol).run)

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
        self._watch_trades(now)
        self._watch_alerts(now)
        self.setups = {k: s for k, s in self.setups.items() if now < s.expires_ts}
        if now - self.recorder.last_flush > FLUSH_MS:
            self.recorder.flush(now)
            self.recorder.last_flush = now
            self._save_checked()
        self.heartbeat["engine"] = now

    def analysis(self, symbol: str, timeframe: str) -> Analysis | None:
        bars = self.states[symbol].closed_bars(timeframe)
        if not bars:
            return None
        key = (symbol, timeframe)
        cached = self._analysis.get(key)
        stamp = hash((len(bars), bars[0].ts, bars[-1]))
        if cached and cached[0] == stamp:
            return cached[1]
        result = analyse(bars, timeframe)
        self._analysis[key] = (stamp, result)
        return result

    def _find_setups(self, state: MarketState, now: int) -> None:
        symbol = state.inst.symbol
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
            self._seen_bar[key] = last.ts
            a = self.analysis(symbol, timeframe)
            if a is None:
                continue
            for strategy in STRATEGIES.values():
                for sig in strategy.signals(a.context, Params())[-1:]:
                    if sig.index == len(a.context.s) - 1:
                        self._add_setup(state.inst, timeframe, strategy.id, sig, a, last.ts + TIMEFRAMES[timeframe])

    def _add_setup(self, inst: Instrument, timeframe: str, strategy: str, sig: Signal, a: Analysis, ts: int) -> None:
        entry = float(a.context.s.close[-1])
        reach = abs(entry - sig.stop) * sig.reward
        long = sig.side is Side.LONG
        setup = Setup(
            f"{inst.symbol}-{timeframe}-{strategy}-{ts}", inst.symbol, timeframe, strategy, sig.side, ts,
            ts + TIMEFRAMES[timeframe], entry, round(float(sig.stop), inst.decimals + 1),
            round(float(entry + reach if long else entry - reach), inst.decimals + 1), sig.reason,
        )  # fmt: skip
        if setup.id not in self.setups:
            self.setups[setup.id] = setup
            log.info("setup found", extra={"cid": setup.id})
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
            "open_risk": sum((t.risk for t in trades), ZERO),
            "open_trades": Decimal(len(trades)),
        }

    def system_errors(self, now: int) -> tuple[str, ...]:
        beat = self.heartbeat.get("engine", 0)
        slow = ("The engine is not keeping up.",) if now - beat > 5000 else ()
        return (*self.faults.values(), *slow)

    def judge(self, setup: Setup, now: int) -> GateResult:
        state = self.states[setup.symbol]
        account = self.account(paper.ledger_for(state.inst), now)
        bars_status, note = state.bars_status(setup.timeframe, now)
        events = tuple((r["ts"], r["name"]) for r in self.db.execute("SELECT ts, name FROM events ORDER BY ts"))
        return evaluate(
            GateInput(
                now=now, inst=state.inst, settings=self.settings, system_errors=self.system_errors(now),
                quote=state.quote if state.connected else None,
                bars_ok=bars_status is Availability.VERIFIED, bars_note=note,
                book_ok=state.book.usable, side=setup.side,
                stop=to_decimal(setup.stop), target=to_decimal(setup.target), expires_ts=setup.expires_ts,
                equity=account["equity"], day_start_equity=account["day_start"], open_risk=account["open_risk"],
                open_trades=int(account["open_trades"]), events=events,
            )
        )  # fmt: skip

    def readings(self, symbol: str, timeframe: str, now: int) -> list[Reading]:
        higher = HIGHER.get(timeframe)
        return read_all(
            View(
                self.states[symbol], timeframe, now, self.analysis(symbol, timeframe),
                self.analysis(symbol, higher) if higher else None, self.cot, self.cot_error, self.walls.get(symbol, []),
            )
        )  # fmt: skip

    def open_paper_trade(self, setup: Setup, now: int) -> int:
        """The gate runs again at this exact moment. An earlier green light on screen counts for nothing."""
        result = self.judge(setup, now)
        inst = self.states[setup.symbol].inst
        readings = self.readings(setup.symbol, setup.timeframe, now)
        evidence = {"groups": combine(readings), "readings": [asdict(r) for r in readings]}
        hold = paper.MAX_HOLD_BARS * TIMEFRAMES[setup.timeframe]
        trade_id = self.broker.open(setup, result, inst, now, hold, evidence)
        self.checked[trade_id] = now
        return trade_id

    # --- open trades and alerts ------------------------------------------------------------------------
    def _watch_trades(self, now: int) -> None:
        for stored in self.broker.open_trades():
            state = self.states[stored.symbol]
            t = replace(stored, checked_ts=max(stored.checked_ts, self.checked.get(stored.id, 0)))
            quote = state.quote
            if quote is None or now - quote.ts > 15_000:
                continue
            if now - t.checked_ts > OFFLINE_GAP_MS and not self._catch_up(t, state, now):
                continue
            hit = paper.check_quote(t, quote, state.inst)
            if hit is None and now >= t.expires_ts:
                price = quote.bid if t.is_long else quote.ask
                slip = state.inst.costs.slippage
                hit = (price - slip if t.is_long else price + slip), "TIME"
            if hit:
                self._close(t, *hit, now, state.inst)
            else:
                self.checked[t.id] = now

    def _catch_up(self, t: paper.PaperTrade, state: MarketState, now: int) -> bool:
        """After a pause, replay the missed candles first. Returns True when it is safe to go on with live prices."""
        for step_name, step in TIMEFRAMES.items():
            rows = state.closed_bars(step_name)
            if rows and rows[0].ts <= t.checked_ts:
                if now > rows[-1].ts + 2 * step + 5000 and state.inst.kind != "cfd":
                    return False
                hit = paper.check_bars(t, rows, step, state.inst)
                if hit:
                    self._close(t, *hit, state.inst)
                    return False
                return True
        return False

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

    def _save_checked(self) -> None:
        self.db.executemany(
            "UPDATE trades SET checked_ts = ? WHERE id = ? AND status = 'OPEN'",
            [(ts, i) for i, ts in self.checked.items()],
        )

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
        bars, checked = await self._checked_history(symbol)
        await self._study(bars, checked, symbol, strategy, timeframe, cost_symbol)

    async def _checked_history(self, symbol: str) -> tuple[list[Bar], history.DataCheck]:
        def work() -> tuple[list[Bar], history.DataCheck]:
            bars = history.load(self.market_db, symbol)
            return bars, history.check(bars)

        bars, checked = await asyncio.to_thread(work)
        if not checked.usable:
            raise ValueError(checked.summary)
        return bars, checked

    async def run_all_studies(self) -> None:
        """Every idea, candle length and market with downloaded history. Tests already done on this exact data are skipped."""
        okx = [s for s, state in self.states.items() if state.inst.source == "okx"]
        ready = [s for s in okx if history.stored(self.market_db, s)[0]]
        if not ready:
            raise ValueError("Download the history of at least one market first.")
        plan = [
            (symbol, costs, strategy, timeframe)
            for symbol in ready
            for costs in ((symbol, "XAUUSD") if INSTRUMENTS[symbol].is_gold else (symbol,))
            for strategy in STRATEGIES
            for timeframe in STUDY_TIMEFRAMES
        ]
        data = {s: await self._checked_history(s) for s in ready}
        for n, (symbol, costs, strategy, timeframe) in enumerate(plan, 1):
            bars, checked = data[symbol]
            done = self.db.execute(
                "SELECT 1 FROM research WHERE symbol=? AND cost_profile=? AND strategy=? AND timeframe=? AND fingerprint=?",
                (symbol, costs, strategy, timeframe, checked.fingerprint),
            ).fetchone()
            if done is None:
                name = f"{STRATEGIES[strategy].name}, {timeframe}, {INSTRUMENTS[symbol].name}"
                self.job["text"] = f"Test {n} of {len(plan)}: {name}"
                await self._study(bars, checked, symbol, strategy, timeframe, costs)

    def tries(self, leave_out: str = "") -> int:
        """Versions tried so far. One tried again on newer data is still the same version, so it counts once."""
        query = "SELECT COUNT(DISTINCT substr(key, instr(key, '|'))) FROM trials WHERE key NOT LIKE ?"
        return int(self.db.execute(query, (leave_out,)).fetchone()[0])

    async def _study(
        self, bars: list[Bar], checked: history.DataCheck, symbol: str, strategy: str, timeframe: str, cost_symbol: str
    ) -> None:
        prefix = f"{checked.fingerprint}|"
        key = f"{prefix}{symbol}|{strategy}|{timeframe}|{cost_symbol}|"
        past = self.tries(f"%|{symbol}|{strategy}|{timeframe}|{cost_symbol}|%")
        body = await asyncio.to_thread(
            lambda: backtest.study(
                history.resample(bars, timeframe), timeframe, strategy, INSTRUMENTS[cost_symbol].costs, past
            )
        )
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
                (now_ms(), symbol, strategy, timeframe, cost_symbol, checked.fingerprint, json.dumps(body)),
            )
            self.db.execute("COMMIT")
        except BaseException:
            self.db.execute("ROLLBACK")
            raise

    @staticmethod
    def save_mt5_password(login: int, password: str) -> None:
        keyring.set_password(mt5_readonly.SERVICE, str(login), password)
