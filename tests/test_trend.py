"""The trend idea and its moving stop, live, after a pause and in the simulator; automatic paper trades; the trade chart."""

import asyncio
import json
import sqlite3
from dataclasses import replace
from decimal import Decimal as D
from types import SimpleNamespace

import numpy as np
import pytest

from marketmind.api import mcp_server, views
from marketmind.core.instruments import INSTRUMENTS, gold_at_broker_costs
from marketmind.core.types import TIMEFRAMES, Bar, Setup, Side
from marketmind.data import history
from marketmind.engine import plan
from marketmind.engine.analysis import analyse
from marketmind.engine.market import MarketState
from marketmind.engine.store import connect
from marketmind.features.volatility import to_series
from marketmind.ledger.ledger import LedgerName
from marketmind.paper import broker as paper
from marketmind.paper import fills
from marketmind.research import backtest
from marketmind.risk.gate import evaluate
from marketmind.strategy import score
from marketmind.strategy.signals import (
    HALF_AT,
    RANGE_BARS,
    STOP_ATR,
    STRATEGIES,
    Params,
    any_breakout,
    channel_breakout,
    range_levels,
    smart_breakout,
    sweep_with_trend,
    trend_any,
    trend_follow,
)
from tests.helpers import random_bars
from tests.test_engine import NOW, w  # noqa: F401
from tests.test_money import good_input

H4 = TIMEFRAMES["4h"]
MINUTE = 60_000
GOLD = INSTRUMENTS["XAU-PERP"]
TREND = STRATEGIES["trend_follow"]


def same_view(bars, step):
    """Every voting candle length sees the same closes at the same moments."""
    s = to_series(bars)
    return {f: replace(s, ts=s.ts + step - TIMEFRAMES[f]) for f in score.FRAMES}


def context(bars, timeframe="4h", costs=GOLD.costs):
    return replace(backtest.make_context(bars, timeframe, same_view(bars, TIMEFRAMES[timeframe])), costs=costs)


# --- the signal -------------------------------------------------------------------------------------------
def flat_then(*closes, calm=130):
    """A calm market between 99 and 101, then candles that close where told."""
    bars, last = [Bar(i * H4, 100.0, 101.0, 99.0, 100.0, 1.0) for i in range(calm)], 100.0
    for c in closes:
        bars.append(Bar(len(bars) * H4, last, max(last, c) + 0.5, min(last, c) - 0.5, c, 1.0))
        last = c
    return bars


def test_the_simple_breakout_rule_is_worked_out_by_hand():
    """Closes at 101 and 99 only touch the old range. 101.2 and 98.4 leave it."""
    ctx = backtest.make_context(flat_then(101.0, 100.0, 99.0, 100.0, 101.7, 100.0, 98.4), "4h")
    p = Params(stop_atr=1.5, reward=2.0)
    long, short = channel_breakout(ctx, p)
    assert (long.index, long.side, long.reward, long.reason) == (134, Side.LONG, 2.0, "New 20-bar high.")
    assert (short.index, short.side, short.reward, short.reason) == (136, Side.SHORT, 2.0, "New 20-bar low.")
    assert long.stop == pytest.approx(101.7 - 1.5 * ctx.v.atr[134])
    assert short.stop == pytest.approx(98.4 + 1.5 * ctx.v.atr[136])


def test_a_close_outside_the_range_gives_a_signal_in_that_direction():
    for close, side in ((101.2, Side.LONG), (98.8, Side.SHORT)):
        ctx = backtest.make_context(flat_then(close), "4h")
        [s] = trend_any(ctx, Params())
        gap = STOP_ATR * float(ctx.v.atr[-1])
        assert (s.index, s.side, s.reward, s.trail, s.half, s.score) == (130, side, 0.0, STOP_ATR, 0.0, None)
        assert s.stop == pytest.approx(close - gap if side is Side.LONG else close + gap)
        assert ("above its range of 55" if side is Side.LONG else "below its range of 55") in s.reason
        assert any_breakout(ctx, Params()) == [replace(s, half=HALF_AT)], "the two ideas differ only in how they end"
        assert smart_breakout(ctx, Params()) == trend_follow(ctx, Params()) == [], "no votes, no score, no trade"
    for quiet in (101.0, 99.0, 100.5):
        assert trend_any(backtest.make_context(flat_then(quiet), "4h"), Params()) == [], "touching the edge is not outside"


def test_the_range_is_the_55_candles_before_and_never_the_candle_itself():
    bars = random_bars(400, 2, step=H4)
    ctx = context(bars)
    high, low = range_levels(ctx.s)
    assert np.isnan(high[:RANGE_BARS]).all() and np.isnan(low[:RANGE_BARS]).all()
    for i in range(RANGE_BARS, 400):
        before = bars[i - RANGE_BARS : i]
        assert (high[i], low[i]) == (max(b.high for b in before), min(b.low for b in before))
    assert all(np.isnan(x).all() for x in range_levels(backtest.make_context(bars[:55], "4h").s))
    cut = context(bars[:300])
    assert trend_follow(cut, Params())
    assert [s for s in trend_follow(ctx, Params()) if s.index < 300] == trend_follow(cut, Params()), "no look into the future"


# --- the moving stop --------------------------------------------------------------------------------------
def test_the_stop_follows_the_best_close_and_never_moves_back():
    assert fills.moved_stop(True, 90.0, 110.0, 6.0) == 104.0 and fills.moved_stop(True, 105.0, 110.0, 6.0) == 105.0
    assert fills.moved_stop(False, 110.0, 90.0, 6.0) == 96.0 and fills.moved_stop(False, 95.0, 90.0, 6.0) == 95.0


def start(side=Side.LONG, entry=100.0, stop=94.0, at=0) -> paper.PaperTrade:
    return paper.PaperTrade(
        1, LedgerName.PAPER, "XAU-PERP", "trend_follow", "4h", side, D(1), D(1), D(str(entry)), D(str(stop)), None, D(6),
        at, at, paper.NO_LIMIT, STOP_ATR, D(str(entry)), at,
    )  # fmt: skip


def test_one_candle_moves_a_live_stop_as_worked_out_by_hand():
    up = paper.follow(start(), Bar(0, 100, 112, 99, 110, 1.0), H4, 2.0, 1)
    assert (up.best, up.stop, up.moved_ts) == (D(110), D(104), H4), "3 x 2 behind the close, not behind the high"
    back = paper.follow(up, Bar(H4, 110, 111, 105, 106, 1.0), H4, 1.0, 1)
    assert (back.best, back.stop, back.moved_ts) == (D(110), D(107), 2 * H4), "a calmer market pulls the stop closer"
    wild = paper.follow(back, Bar(2 * H4, 106, 109, 105, 108, 1.0), H4, 9.0, 1)
    assert wild.stop == D(107), "a wilder market never loosens it"
    down = paper.follow(start(Side.SHORT, 100, 106), Bar(0, 100, 101, 88, 90, 1.0), H4, 2.0, 1)
    assert (down.best, down.stop) == (D(90), D(96))


@pytest.mark.parametrize("early", [False, True])
@pytest.mark.parametrize("seed", range(6))
def test_paper_trading_and_the_simulator_agree_on_every_trade(seed, early):
    """The same candles through the code that runs live, and through the code that produced the published numbers."""
    bars = random_bars(3_000, seed + 20, step=H4)
    ctx = backtest.make_context(bars, "4h")
    costs = GOLD.costs
    found = (any_breakout if early else trend_any)(ctx, Params())
    tested = backtest.simulate(ctx, found, costs)
    assert len(tested) > 20 and any(r.half_index is not None for r in tested) is early
    signals = {s.index: s for s in found}
    for r in tested:
        s = signals[r.entry_index - 1]
        t = replace(
            start(s.side, round(r.entry, 6), s.stop, bars[r.entry_index].ts), best=D(str(bars[s.index].close)),
            moved_ts=bars[s.index].ts + H4, half=D(str(r.entry + s.half * (r.entry - s.stop))) if early else None,
        )  # fmt: skip
        halved = None
        for i in range(r.entry_index, r.exit_index + 1):
            hit = paper.check_bars(t, [bars[i]], H4, GOLD)
            if hit and hit[1] == "HALF":
                t, halved = replace(t, half_ts=hit[2], stop=fills.moved_stop(t.is_long, t.stop, t.entry, D(0))), i
                assert float(hit[0]) == pytest.approx(r.entry + 0.5 * (r.entry - s.stop))
            elif hit:
                break
            t = replace(paper.follow(t, bars[i], H4, float(ctx.v.atr[i]), 6), checked_ts=bars[i].ts + H4)
        assert hit and (i, hit[1]) == (r.exit_index, "STOP") and halved == r.half_index, r
        assert float(hit[0]) == pytest.approx(r.exit, abs=1e-5)


def test_the_simulator_keeps_a_trade_open_only_when_asked():
    bars = flat_then(*(101.2 + i for i in range(20)))
    ctx = backtest.make_context(bars, "4h")
    signals = trend_any(ctx, Params())
    assert backtest.simulate(ctx, signals, GOLD.costs) == []
    [t] = backtest.simulate(ctx, signals, GOLD.costs, keep_open=True)
    assert (t.reason, t.entry_index, t.exit_index, t.side) == ("OPEN", 131, 149, Side.LONG) and t.r > 1
    assert t.stop == pytest.approx(bars[-1].close - STOP_ATR * float(ctx.v.atr[-1])), "the stop it has now"


# --- a trade with a moving stop in the running app --------------------------------------------------------
def trending(world, side=Side.LONG, count=200):
    """Practice gold with calm 4-hour candles behind it, and a trend trade opened now."""
    state = world.e.states["DEMO-GOLD"]
    open_ts = world.now - world.now % H4
    way = 1 if side is Side.LONG else -1
    state.bars["4h"] = [Bar(open_ts - (count - i) * H4, 3000, 3005, 2995, 3000, 1.0) for i in range(count)]
    world.price("DEMO-GOLD", 3000)
    world.do("ADD_ENTRY", ledger="PRACTICE", kind="DEPOSIT", amount="10000")
    s = Setup("t1", "DEMO-GOLD", "4h", "trend_follow", side, open_ts, open_ts + H4, 3000.0, 3000.0 - 30 * way, None, "x", 3.0)
    world.e.setups["t1"] = s
    got = world.do("TAKE_SETUP", setup_id="t1")
    assert got["ok"], got
    return state, open_ts


def close_candle(world, state, ts, close):
    state.bars["4h"].append(Bar(ts, 3000, max(3005, close + 5), min(2995, close - 5), close, 1.0))


@pytest.mark.parametrize(("side", "way"), [(Side.LONG, 1), (Side.SHORT, -1)])
def test_a_live_stop_moves_once_per_candle_and_then_ends_the_trade(w, side, way):  # noqa: F811
    state, ts = trending(w, side)
    [t] = w.e.broker.open_trades()
    assert (t.target, t.expires_ts, t.trail, t.best, t.stop) == (None, paper.NO_LIMIT, 3.0, D(3000), D(3000 - 30 * way))
    w.advance(ts + H4 + 1000 - w.now)
    w.e.db.execute("UPDATE trades SET checked_ts = ?", (w.now,))
    close_candle(w, state, ts, 3040.0 if way > 0 else 2960.0)
    w.price("DEMO-GOLD", 3040 if way > 0 else 2960)
    w.e._watch_trades(w.now)
    [moved] = w.e.broker.open_trades()
    atr = float(analyse(state.closed_bars("4h"), "4h", {}, GOLD.costs).context.v.atr[-1])
    assert float(moved.stop) == pytest.approx(3000 + way * (40 - 3 * atr), abs=0.02) and moved.moved_ts == ts + H4
    assert any("the stop moved to" in n["text"] for n in w.e.notices)
    count = len(w.e.notices)
    w.e._watch_trades(w.now)
    assert len(w.e.notices) == count, "it moves once per candle"
    body = views.paper(w.e, LedgerName.PRACTICE)
    assert body["open"][0]["target"] is None and body["open"][0]["stop"] == str(moved.stop)
    w.price("DEMO-GOLD", float(moved.stop) - way)
    w.e._watch_trades(w.now)
    row = w.e.db.execute("SELECT * FROM trades").fetchone()
    assert (row["status"], row["exit_reason"]) == ("CLOSED", "STOP") and D(row["gross"]) > 0, "a stop can lock in a profit"
    w.e.ledger.verify(LedgerName.PRACTICE)


@pytest.mark.parametrize("dip", [None, 3015.0, 2960.0])
def test_a_pause_is_replayed_with_the_stop_moving_between_the_missed_candles(w, dip):  # noqa: F811
    state, ts = trending(w)
    w.advance(ts + 2 * H4 + 30_000 - w.now)
    minute = lambda m, low: Bar(m, 3040, 3041, low, 3040, 1.0)  # noqa: E731
    first = w.e.broker.open_trades()[0].opened_ts // MINUTE * MINUTE
    # The dip comes one hour into the second candle, after the first one has moved the stop up.
    when = ts + H4 + 60 * MINUTE
    state.bars["1m"] = [minute(m, dip if dip and m == when else 3039) for m in range(first, w.now - w.now % MINUTE, MINUTE)]
    close_candle(w, state, ts, 3040.0)
    state.bars["4h"].append(Bar(ts + H4, 3040, 3045, 3035, 3040, 1.0))
    w.price("DEMO-GOLD", 3040)
    w.e._watch_trades(w.now)
    row = w.e.db.execute("SELECT * FROM trades").fetchone()
    if dip is None:
        assert row["status"] == "OPEN" and D(row["stop"]) > 3000 and row["moved_ts"] == ts + 2 * H4
        return
    stop = 3040 - 3 * float(analyse(state.closed_bars("4h")[:-1], "4h", {}, GOLD.costs).context.v.atr[-1])
    hit = dip < stop
    assert (row["status"], row["closed_ts"]) == (("CLOSED", when + MINUTE) if hit else ("OPEN", None))


@pytest.mark.parametrize(("side", "way"), [(Side.LONG, 1), (Side.SHORT, -1)])
def test_missed_candles_are_replayed_by_hand(side, way):
    """Opened at 100 in the middle of minute 10, stop 5 away, target 10 away."""
    at = 10 * MINUTE + 30_000
    t = paper.PaperTrade(
        1, LedgerName.PAPER, "XAU-PERP", "own", "1m", side, D(1), D(1), D(100), D(100 - 5 * way), D(100 + 10 * way), D(5),
        at, at, 20 * MINUTE,
    )  # fmt: skip

    def candle(minute, near, far, closed=True):
        """From 100, once `near` against the trade and once `far` with it, back to 100."""
        ends = sorted((100.0 - way * near, 100.0 + way * far))
        return Bar(minute * MINUTE, 100.0, ends[1], ends[0], 100.0, 1.0, closed)

    def ended(*bars):
        found = paper.check_bars(t, bars, MINUTE, GOLD)
        return found and (found[1], found[2] // MINUTE)

    calm = candle(11, 1, 1)
    assert ended() is ended(calm) is None
    assert ended(calm, candle(12, 1, 12), candle(13, 9, 1)) == ("TARGET", 13)
    assert ended(calm, candle(12, 9, 1), candle(13, 1, 12)) == ("STOP", 13)
    assert ended(calm, candle(12, 9, 12)) == ("STOP", 13), "both in one candle counts as the stop"
    # Candles from before the trade are passed over, and the search goes on after them.
    assert ended(candle(9, 9, 12), calm, candle(12, 1, 12)) == ("TARGET", 13)
    # In the candle it opened in, only a stop counts. A candle that starts with the trade counts in full.
    assert ended(candle(10, 1, 12)) is None and ended(candle(10, 9, 1)) == ("STOP", 11)
    t = replace(t, opened_ts=10 * MINUTE)
    assert ended(candle(10, 1, 12)) == ("TARGET", 11)
    assert ended(candle(12, 9, 12, closed=False)) is None
    assert ended(calm, candle(18, 1, 1)) is None and ended(calm, candle(19, 1, 1)) == ("TIME", 20)


def test_a_database_from_the_first_version_opens_and_keeps_its_trades(tmp_path):
    path = tmp_path / "old.db"
    old = sqlite3.connect(path)
    old.execute(
        "CREATE TABLE trades(id INTEGER PRIMARY KEY AUTOINCREMENT, ledger TEXT NOT NULL, symbol TEXT NOT NULL,"
        "strategy TEXT NOT NULL, timeframe TEXT NOT NULL, side TEXT NOT NULL, volume TEXT NOT NULL, units TEXT NOT NULL,"
        "entry TEXT NOT NULL, stop TEXT NOT NULL, target TEXT NOT NULL, risk TEXT NOT NULL, opened_ts INTEGER NOT NULL,"
        "checked_ts INTEGER NOT NULL, expires_ts INTEGER NOT NULL, status TEXT NOT NULL, exit TEXT, closed_ts INTEGER,"
        "exit_reason TEXT, gross TEXT, costs TEXT, note TEXT NOT NULL DEFAULT '', reason TEXT NOT NULL,"
        "evidence TEXT NOT NULL)"
    )
    old.execute(
        "INSERT INTO trades(ledger,symbol,strategy,timeframe,side,volume,units,entry,stop,target,risk,opened_ts,checked_ts,"
        "expires_ts,status,reason,evidence) VALUES ('PAPER','XAU-PERP','own','15m','long','1','0.001','3000','2990','3020',"
        "'5',1,1,9,'OPEN','r','{}')"
    )
    old.commit()
    old.close()
    for _ in range(2):  # the second start finds the new columns already there
        db = connect(path)
        [t] = paper.PaperBroker(db, None).open_trades()
        assert (t.entry, t.target, t.trail, t.best, t.moved_ts) == (D(3000), D(3020), 0.0, 0, 0)
        assert (t.half, t.half_ts, t.banked_gross, t.open_risk, t.score) == (None, 0, 0, D(5), None)
        db.close()


def test_the_gate_judges_a_trade_without_a_target():
    ok = evaluate(good_input(target=None))
    assert ok.primary is None and "moves along" in next(c for c in ok.checks if c.name == "Stop and target").message
    for change in ({"stop": D(3001)}, {"side": Side.SHORT}, {"stop": D("NaN")}, {"stop": D(0)}):
        assert evaluate(good_input(target=None, **change)).primary.name == "Stop and target", change


# --- paper trades that open by themselves -----------------------------------------------------------------
def ready(world, strategy="smart_breakout", timeframe="4h", late=0):
    world.do("ADD_ENTRY", ledger="PRACTICE", kind="DEPOSIT", amount="10000")
    world.price("DEMO-GOLD", 3000)
    made = world.now - late
    world.e.setups["a"] = Setup(
        "a", "DEMO-GOLD", timeframe, strategy, Side.LONG, made, made + H4, 3000.0, 2980.0, None, "x", 3.0
    )  # fmt: skip


def trades(world):
    return world.e.db.execute("SELECT COUNT(*) FROM trades").fetchone()[0]


def test_an_allowed_signal_is_taken_once_and_only_when_switched_on(w):  # noqa: F811
    assert w.e.settings.auto_paper is False, "off until the owner switches it on"
    ready(w)
    w.advance(1000)
    w.demo.step(w.now)
    w.e.tick(w.now)
    assert trades(w) == 0
    assert w.do("UPDATE_SETTINGS", changes={"auto_paper": True})["ok"]
    for _ in range(3):
        w.advance(1000)
        w.price("DEMO-GOLD", 3000)
        w.e.tick(w.now)
    assert trades(w) == 1 and [n for n in w.e.notices if "opened by itself: Smart breakout" in n["text"]]
    # Another signal of the same idea waits until the first trade is finished, as in the tests.
    w.e.setups["b"] = replace(w.e.setups["a"], id="b", created_ts=w.now)
    w.e._auto_trade(w.now)
    assert trades(w) == 1 and "already has a paper trade" in w.do("TAKE_SETUP", setup_id="b")["error"]
    assert next(s for s in views.setups(w.e)["setups"] if s["id"] == "b")["taken"] is True


def test_the_screen_says_when_a_signal_is_too_old_for_an_automatic_trade(w):  # noqa: F811
    ready(w)
    made = w.e.setups["a"].created_ts
    assert not w.e.late(w.e.setups["a"], made + H4 // 4) and w.e.late(w.e.setups["a"], made + H4 // 4 + 1)
    for age, late in ((MINUTE, False), (2 * H4 // 3, True)):
        w.e.setups["a"] = replace(w.e.setups["a"], created_ts=views.now_ms() - age)
        assert next(x for x in views.setups(w.e)["setups"] if x["id"] == "a")["late"] is late


@pytest.mark.parametrize("why", ["late", "idea that did not pass", "stop switch", "no money"])
def test_a_signal_is_not_taken_by_itself(w, why):  # noqa: F811
    idea = ("squeeze_breakout", "1h") if why.startswith("idea") else ("smart_breakout", "4h")
    ready(w, *idea, late=H4 // 4 + 1 if why == "late" else 0)
    w.do("UPDATE_SETTINGS", changes={"auto_paper": True, "kill_switch": why == "stop switch"})
    if why == "no money":
        w.do("ADD_ENTRY", ledger="PRACTICE", kind="WITHDRAWAL", amount="10000")
    w.e._auto_trade(w.now)
    assert trades(w) == 0


def test_a_failure_while_opening_by_itself_leaves_nothing_behind(w, monkeypatch):  # noqa: F811
    ready(w)

    def broken(*_):
        w.e.db.execute("INSERT INTO events(ts, name) VALUES (1, 'half done')")
        raise RuntimeError("disk")

    monkeypatch.setattr(w.e, "open_paper_trade", broken)
    with pytest.raises(RuntimeError):
        w.e._auto_trade(w.now)
    assert not w.e.db.in_transaction and w.e.db.execute("SELECT COUNT(*) FROM events").fetchone()[0] == 0


# --- the trade chart --------------------------------------------------------------------------------------
CHEAP = replace(GOLD.costs, fee_bps=D("0.1"), assumed_spread=D("0.01"), slippage=D(0))


@pytest.fixture
def easy(monkeypatch):
    """The scorer likes every breakout it can judge."""
    model = {**score.model(), "threshold": 0.0}
    monkeypatch.setattr(score, "model", lambda: model)


def planned(bars, timeframe="4h", costs=GOLD.costs):
    a = analyse(bars, timeframe, same_view(bars, TIMEFRAMES[timeframe]), costs)
    return a, {p["id"]: p for p in plan.plans(a, replace(GOLD, costs=costs))}


def test_the_chart_shows_exactly_the_levels_that_would_trade():
    """If the next candle closes just past a shown level, that very signal must appear, and just before it must not."""
    seen = 0
    for seed in range(12):
        bars = random_bars(400, seed, step=H4)
        a, p = planned(bars)
        for level in p["trend_follow"]["levels"]:
            if p["trend_follow"]["signal"]:
                continue
            way = 1 if level["side"] is Side.LONG else -1
            for past in (0.1, -0.1):
                close = level["price"] + way * past
                last = bars[-1]
                bar = Bar(last.ts + H4, last.close, max(last.close, close), min(last.close, close), close, 1.0)
                after = trend_any(backtest.make_context([*bars, bar], "4h"), Params())
                fired = [s for s in after if s.index == 400]
                assert [s.side for s in fired] == ([level["side"]] if past > 0 else [])
            assert level["target"] is None and way * (level["price"] - level["stop"]) == pytest.approx(
                3 * a.context.v.atr[-1]
            )
            seen += 1
    assert seen > 10


def test_the_squeeze_and_sweep_levels_follow_their_own_rules():
    kinds = set()
    for seed in range(40):
        a, p = planned(random_bars(500, seed, step=H4))
        v = a.context.v
        q = p["squeeze_breakout"]
        if not q["signal"] and not q["running"]:
            quiet = bool((v.bandwidth_rank[-5:] <= 0.2).any())
            assert bool(q["levels"]) == ("is quiet" in q["text"])
            kinds.add(("squeeze", bool(q["levels"]), quiet or not q["levels"]))
            for x in q["levels"]:
                assert x["price"] == pytest.approx(v.upper[-1] if x["side"] is Side.LONG else v.lower[-1])
                assert abs(x["target"] - x["price"]) == pytest.approx(2 * abs(x["price"] - x["stop"]))
        z = p["sweep_reversal"]
        for x in [] if z["signal"] or z["running"] else z["levels"]:
            up = v.ema_fast[-1] > v.ema_slow[-1]
            assert x["side"] is (Side.LONG if up else Side.SHORT) and ("trend is up" in z["text"]) == bool(up)
            kind = "SWING_LOW" if up else "SWING_HIGH"
            assert x["price"] in [e.price for e in a.context.events if e.kind == kind]
            kinds.add(("sweep", True, True))
    assert len(kinds) == 3, kinds


def test_a_dip_past_the_shown_sweep_level_gives_that_very_signal():
    seen = 0
    for seed in range(60):
        bars = random_bars(400, seed, step=H4)
        a, p = planned(bars)
        z, atr = p["sweep_reversal"], a.context.v.atr[-1]
        for level in [] if z["signal"] or z["running"] else z["levels"]:
            way, last = (1 if level["side"] is Side.LONG else -1), bars[-1]
            poke, back = level["price"] - way * 0.25 * atr, level["price"] + way * 0.01 * atr
            bar = Bar(last.ts + H4, last.close, max(last.close, poke, back), min(last.close, poke, back), back, 1.0)
            after = backtest.make_context([*bars, bar], "4h")
            if (after.v.ema_fast[-1] > after.v.ema_slow[-1]) != (way == 1):
                continue
            fired = [s for s in sweep_with_trend(after, Params()) if s.index == 400]
            assert [s.side for s in fired] == [level["side"]]
            # The shown stop assumes a dip of a quarter of a normal candle, which is what this candle did.
            # Only this candle's own size may still move it a little.
            grown = 0.25 * Params().stop_atr * (after.v.atr[-1] - atr)
            assert fired[0].stop == pytest.approx(level["stop"] - way * grown)
            seen += 1
    assert seen > 10


def by_hand(events=(), fast=(2.0, 2.0), slow=(1.0, 1.0), ranks=(0.9,) * 6, upper=110.0, lower=90.0):
    v = SimpleNamespace(
        ema_fast=np.array(fast), ema_slow=np.array(slow), bandwidth_rank=np.array(ranks),
        upper=np.array([upper]), lower=np.array([lower]),
    )  # fmt: skip
    rows = [SimpleNamespace(kind=k, direction=d, price=x) for k, d, x in events]
    return SimpleNamespace(context=SimpleNamespace(v=v, events=rows))


LOW, HIGH = ("SWING_LOW", "", 95.0), ("SWING_HIGH", "", 105.0)
NO_LOW = "The trend is up. Waiting for a new recent low to form."
NO_HIGH = "The trend is down. Waiting for a new recent high to form."
DIP = "The trend is up. Waiting for price to dip below the recent low and close back above it."
POKE = "The trend is down. Waiting for price to poke above the recent high and close back below it."


@pytest.mark.parametrize(
    ("up", "events", "text", "price"),
    [
        (True, [], NO_LOW, None),
        (True, [HIGH], NO_LOW, None),
        (True, [LOW], DIP, 95.0),
        (True, [LOW, ("SWING_LOW", "", 96.0)], DIP, 96.0),
        (True, [LOW, HIGH, ("SWEEP_HIGH", "down", 105.0), ("BOS", "up", 105.0), ("CHOCH", "up", 105.0)], DIP, 95.0),
        (True, [LOW, ("GAP", "down", 1.0)], DIP, 95.0),
        (True, [LOW, ("SWEEP_LOW", "up", 95.0)], NO_LOW, None),
        (True, [LOW, ("BOS", "down", 95.0)], NO_LOW, None),
        (True, [LOW, ("CHOCH", "down", 95.0)], NO_LOW, None),
        (False, [], NO_HIGH, None),
        (False, [LOW], NO_HIGH, None),
        (False, [HIGH], POKE, 105.0),
        (False, [HIGH, LOW, ("SWEEP_LOW", "up", 95.0), ("BOS", "down", 95.0), ("GAP", "up", 1.0)], POKE, 105.0),
        (False, [HIGH, ("SWEEP_HIGH", "down", 105.0)], NO_HIGH, None),
        (False, [HIGH, ("BOS", "up", 105.0)], NO_HIGH, None),
        (False, [HIGH, ("CHOCH", "up", 105.0)], NO_HIGH, None),
    ],
)  # fmt: skip
def test_which_sweep_level_still_counts(up, events, text, price):
    # The older of the two averages points the other way, so only the newest candle may be used.
    a = by_hand(events, fast=(1.5, 2.0 if up else 1.0), slow=(1.8, 1.7) if up else (1.2, 1.3))
    got, levels = plan._sweep(a, 4.0)
    assert got == text
    way, p = (1 if up else -1), Params()
    stop = price and price - way * (0.25 * p.stop_atr + 0.25) * 4.0
    side = Side.LONG if up else Side.SHORT
    want = (
        [{"side": side, "price": price, "stop": stop, "target": price + p.reward * (price - stop), "half": None}]
        if price
        else []
    )
    assert levels == want
    young = by_hand(events, slow=(1.0, np.nan))
    assert plan._sweep(young, 4.0) == ("It needs more candles first.", [])


@pytest.mark.parametrize(
    ("ranks", "quiet"),
    [
        ((0.9, 0.9, 0.9, 0.9, 0.9, 0.9), False),
        ((0.1, 0.9, 0.9, 0.9, 0.9, 0.9), False),  # quiet, but six candles ago
        ((0.9, 0.2, 0.9, 0.9, 0.9, 0.9), True),
        ((0.9, 0.9, 0.9, 0.9, 0.9, 0.1), True),
        ((0.1, np.nan, 0.1, 0.1, 0.1, 0.1), False),
    ],
)
def test_the_squeeze_levels_by_hand(ranks, quiet):
    text, levels = plan._squeeze(by_hand(ranks=ranks), 4.0)
    if not quiet:
        assert (text, levels) == ("Waiting for a quiet spell. The market is moving too much for this idea.", [])
        return
    gap, r = Params().stop_atr * 4.0, Params().reward
    assert text == "The market is quiet. Waiting for a candle to close outside the bands."
    assert levels == [
        {"side": Side.LONG, "price": 110.0, "stop": 110.0 - gap, "target": 110.0 + r * gap, "half": None},
        {"side": Side.SHORT, "price": 90.0, "stop": 90.0 + gap, "target": 90.0 - r * gap, "half": None},
    ]


def test_the_score_by_hand():
    assert plan.score([2.0, 1.0, -1.0, 0.0]) == {
        "trades": 4, "wins": 2, "losses": 2, "win_rate": 0.5,
        "average_win": 1.5, "average_loss": -0.5, "mean_r": 0.5, "total_r": 2.0,
    }  # fmt: skip
    assert plan.score([])["mean_r"] is plan.score([])["average_win"] is plan.score([])["average_loss"] is None


def test_everything_the_chart_is_told_matches_the_simulator():
    """With low costs, so that every idea trades often enough on made-up candles."""
    told = set()
    for seed in range(60):
        a, found = planned(random_bars(700, seed, step=H4), costs=CHEAP)
        ctx = a.context
        for s in STRATEGIES.values():
            p = found[s.id]
            params = Params(STOP_ATR, 0.0) if s.scored else Params()
            signals = s.signals(ctx, params)
            trades = backtest.simulate(ctx, signals, CHEAP, keep_open=True)
            rows = [
                {"side": t.side, "from": int(ctx.s.ts[t.entry_index]), "to": int(ctx.s.ts[t.exit_index]),
                 "entry": t.entry, "exit": t.exit, "stop": t.stop, "r": t.r, "reason": t.reason,
                 "half_ts": None if t.half_index is None else int(ctx.s.ts[t.half_index])}
                for t in trades
            ]  # fmt: skip
            still = rows.pop() if rows and rows[-1]["reason"] == "OPEN" else None
            assert (p["trades"], p["running"]) == (rows[-60:], still)
            assert p["score"] == plan.score([r["r"] for r in rows])
            assert (p["id"], p["name"], p["idea"], p["fits"], p["timeframes"]) == (s.id, s.name, s.idea, True, s.timeframes)
            assert p["since"] == int(ctx.s.ts[49 if s.scored else 0]) and p["long_check"] == plan.checked(
                s.id, replace(GOLD, costs=CHEAP)
            )
            if still:
                assert (p["text"], p["levels"], p["signal"]) == ("In a trade now, by its own rule.", [], False)
            elif signals and signals[-1].index == len(ctx.s) - 1:
                x = signals[-1]
                word, close = ("buy" if x.side is Side.LONG else "sell"), float(ctx.s.close[-1])
                assert p["text"] == f"It gave a {word} signal when the last candle closed." and p["signal"]
                target = close + x.reward * (close - x.stop) if x.reward else None
                assert p["levels"] == [
                    {
                        "side": x.side,
                        "price": close,
                        "stop": x.stop,
                        "target": target,
                        "half": close + x.half * (close - x.stop) if x.half else None,
                    }
                ]
            told.add((s.id, bool(still)))
    assert len(told) == 10
    # A market that has not moved at all has no usual candle size, so there is no stop to show.
    still_market = [Bar(i * H4, 100.0, 100.0, 100.0, 100.0, 1.0) for i in range(200)]
    _, found = planned(still_market)
    assert {(p["text"], bool(p["levels"])) for p in found.values()} == {("It needs more candles first.", False)}
    few = random_bars(60, 1, step=H4)
    assert analyse(few[1:], "4h", {}, GOLD.costs) is None, "60 candles are the least the chart needs"
    _, found = planned(few)
    assert found["trend_follow"]["text"] == "Waiting for a candle to close outside the range of the last 55 candles."


@pytest.mark.parametrize("way", [1, -1])
def test_a_fresh_sell_or_buy_is_told_with_its_own_stop(way, easy):
    a, p = planned(flat_then(100 + 1.2 * way))
    word, side = ("buy", Side.LONG) if way == 1 else ("sell", Side.SHORT)
    t = p["trend_follow"]
    assert t["text"] == f"It gave a {word} signal when the last candle closed."
    close = 100 + 1.2 * way
    assert t["levels"] == [
        {"side": side, "price": close, "stop": close - way * 3 * a.context.v.atr[-1], "target": None, "half": None}
    ]


def test_a_fresh_signal_a_running_trade_and_the_score(easy):
    _, p = planned(flat_then(101.2))
    t = p["trend_follow"]
    assert t["signal"] and "buy signal" in t["text"] and [x["price"] for x in t["levels"]] == [101.2]
    _, p = planned(flat_then(*(101.2 + i for i in range(20))))
    t = p["trend_follow"]
    assert not t["signal"] and t["levels"] == [] and t["running"]["side"] is Side.LONG and t["score"]["trades"] == 0
    assert t["score"]["win_rate"] is None and t["score"]["total_r"] == 0
    _, p = planned(random_bars(900, 3, step=H4))
    t = p["trend_follow"]
    s, r = t["score"], [x["r"] for x in t["trades"]]
    assert s["trades"] == len(r) == s["wins"] + s["losses"] and s["total_r"] == pytest.approx(sum(r))
    assert s["win_rate"] == pytest.approx(np.mean(np.array(r) > 0)) and s["average_win"] > 0 >= s["average_loss"]
    assert not any(x["auto"] for x in p.values()), "nothing earns at OKX gold fees"
    _, p = planned(random_bars(900, 3, step=H4), costs=INSTRUMENTS["XAUUSD"].costs)
    assert [k for k, x in p.items() if x["auto"]] == ["smart_breakout", "trend_follow", "high_win_rate"]
    _, p = planned(random_bars(900, 3), "15m")
    assert p["trend_follow"] == {
        "id": "trend_follow", "name": TREND.name, "idea": TREND.idea, "fits": False, "timeframes": ("1h", "2h", "3h", "4h")
    }  # fmt: skip


def test_the_plan_is_worked_out_once_per_candle(w, monkeypatch):  # noqa: F811
    real, calls = plan.plans, []
    monkeypatch.setattr(plan, "plans", lambda *x: calls.append(1) or real(*x))
    first = w.e.plans("DEMO-GOLD", "1h")
    assert w.e.plans("DEMO-GOLD", "1h") is first and len(calls) == 1
    assert w.e.plans("XAU-PERP", "1h") == [] and views.plan(w.e, "XAU-PERP", "1h")["ideas"] == []
    body = json.loads(json.dumps(views.plan(w.e, "DEMO-GOLD", "1h")))
    assert [i["research"] for i in body["ideas"]] == ["NOT_TESTED"] * 5


def test_the_long_check_is_complete_and_honest():
    check = plan.long_check()
    assert set(check["ideas"]) == set(STRATEGIES)
    for name, x in check["ideas"].items():
        g, a = x["groups"], x["all"]
        assert g["gold_broker"]["trades"] + g["crypto"]["trades"] == a["trades"] == sum(y["trades"] for y in x["years"])
        assert (
            a["trades"] == sum(y["trades"] for y in x["sides"].values()) == sum(y["trades"] for y in x["timeframes"].values())
        )
        assert set(x["timeframes"]) == set(STRATEGIES[name].timeframes) and a["low"] < a["mean_r"] < a["high"]
        won = a["win_rate"]
        assert won * a["average_win"] + (1 - won) * a["average_loss"] == pytest.approx(a["mean_r"], abs=1e-3), name
        assert bool(x["results"]) is STRATEGIES[name].scored
    market = {k: INSTRUMENTS[k] for k in ("XAUUSD", "XAU-PERP", "BTC-PERP", "ETH-PERP")}
    paying = {(s, k) for s in STRATEGIES for k, i in market.items() if plan.earned(s, i)}
    ahead = ("smart_breakout", "high_win_rate", "trend_follow")
    assert paying == {(s, k) for s in ahead for k in ("XAUUSD", "BTC-PERP", "ETH-PERP")}
    assert "results" not in plan.checked("smart_breakout", GOLD) and plan.checked("trend_follow", GOLD)["group"] == "gold_okx"
    assert plan.market_group(gold_at_broker_costs()) == "gold_broker"


# --- candles kept between two starts ----------------------------------------------------------------------
def test_chart_candles_survive_a_restart_unless_they_are_too_old_or_broken(tmp_path):
    db = sqlite3.connect(tmp_path / "h.db")
    db.executescript(history.SCHEMA)
    state = MarketState(GOLD)
    step = TIMEFRAMES["15m"]
    end = NOW - NOW % step
    rows = [replace(b, ts=end - (200 - i) * step) for i, b in enumerate(random_bars(200, 2))]
    state.merge_bars("15m", rows, NOW)
    for _ in range(2):
        history.remember(db, state)
    assert db.execute("SELECT COUNT(*) FROM chart_bars").fetchone()[0] == 200
    again = MarketState(GOLD)
    history.recall(db, again, NOW + step)
    assert again.closed_bars("15m") == state.closed_bars("15m")
    old = MarketState(GOLD)
    history.recall(db, old, NOW + 281 * step)
    assert not old.bars.get("15m"), "too far behind to be joined up"
    history.recall(db, old, rows[-1].ts + 279 * step)
    assert len(old.closed_bars("15m")) == 200, "just near enough"
    db.execute("DELETE FROM chart_bars WHERE ts = ?", (rows[50].ts,))
    holed = MarketState(GOLD)
    history.recall(db, holed, NOW)
    assert not holed.bars.get("15m"), "a hole is never shown"
    db.close()


def test_a_long_pause_leaves_no_lasting_hole_in_the_kept_candles(tmp_path):
    db = sqlite3.connect(tmp_path / "h.db")
    db.executescript(history.SCHEMA)
    step = TIMEFRAMES["1m"]
    end = NOW - NOW % step
    rows = [replace(b, ts=end - (900 - i) * step) for i, b in enumerate(random_bars(900, 2))]

    def keep(part):
        state = MarketState(GOLD)
        state.merge_bars("4h", [], NOW)  # nothing yet for this one, which must not hold up the others
        state.merge_bars("1m", part, NOW)
        history.remember(db, state)

    def kept():
        again = MarketState(GOLD)
        history.recall(db, again, NOW)
        return again.closed_bars("1m")

    keep(rows[:300])
    keep(rows[600:])  # the app was off for hours, and the newest candles come first
    assert kept() == rows[600:], "the older ones could not be joined up, so they are dropped"
    keep(rows)
    assert kept() == rows
    newer = [*rows[1:], replace(rows[-1], ts=end)]
    state = MarketState(GOLD)
    state.merge_bars("1m", newer, NOW + step)
    history.remember(db, state)
    assert [r[0] for r in db.execute("SELECT ts FROM chart_bars ORDER BY ts")] == [b.ts for b in newer]
    db.close()


# --- Claude ----------------------------------------------------------------------------------------------
def test_connect_starts_the_app_only_when_it_is_not_running(monkeypatch):
    answers = [{"error": "x"}, {"error": "x"}]
    markets = [
        {"name": "Practice", "bid": "1", "simulated": True},
        {"name": "Gold", "bid": "3000", "simulated": False},
    ]
    live = {"version": "2", "setups": 0, "system_errors": [], "online": True, "instruments": markets}
    started = []
    monkeypatch.setattr(mcp_server, "_get", lambda _: answers.pop(0) if answers else live)
    monkeypatch.setattr(mcp_server, "start_app", lambda: started.append(1))
    monkeypatch.setattr(mcp_server.time, "sleep", lambda _: None)

    def call():
        text = asyncio.run(mcp_server.build().call_tool("connect", {})).content[0].text
        return json.loads(text)

    first = call()
    assert first["connected"] and first["started_now"] and first["live_prices"] == {"Practice": "1", "Gold": "3000"}
    assert started == [1] and call()["started_now"] is False and started == [1]
    monkeypatch.setattr(mcp_server, "START_SECONDS", 0)
    answers.extend([{"error": "x"}] * 5)
    assert call()["connected"] is False


def test_the_app_is_started_apart_from_the_connection(monkeypatch):
    calls = []
    monkeypatch.setattr(mcp_server.subprocess, "Popen", lambda *a, **k: calls.append((a, k)))
    for system, console, session in (("linux", 0, True), ("win32", 0x10, False)):
        monkeypatch.setattr(mcp_server.sys, "platform", system)
        mcp_server.start_app()
        (command,), options = calls.pop()
        assert command[1:] == ["-m", "marketmind"] and options["stdin"] == mcp_server.subprocess.DEVNULL
        assert (options["creationflags"], options["start_new_session"]) == (console, session)
        assert (options["stdout"] is None) == (system == "win32"), "Claude reads this output, so nothing may leak into it"
