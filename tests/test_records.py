"""Version 5: forecasts that cannot be changed, followed signals, models, jobs, the small challenge account and backups."""

import asyncio
import json
import math
import sqlite3
from dataclasses import replace
from decimal import Decimal as D

import numpy as np
import pytest

from marketmind.core.clock import gold_market_open
from marketmind.core.instruments import INSTRUMENTS
from marketmind.core.types import TIMEFRAMES, Bar, Setup, Side
from marketmind.data import history
from marketmind.engine import backup, challenge, forecasts, keeper, registry, shadow, store
from marketmind.engine.app import Engine
from marketmind.features.volatility import to_series
from marketmind.ledger.ledger import Kind, LedgerBook, LedgerName
from marketmind.research import three_way
from marketmind.strategy import score
from tests.helpers import random_bars
from tests.test_engine import w  # noqa: F401

HOUR, H4, DAY = 3_600_000, 4 * 3_600_000, 86_400_000
BTC = INSTRUMENTS["BTC-PERP"]


def fill(world, symbol="BTC-PERP", until=None, days=130, seed=3, price=60_000.0, vol=90.0):
    """Real-looking candles of every length, all closed by `until`."""
    until = until or world.now - world.now % HOUR
    n = days * 96
    rows = [replace(b, ts=until - (n - i) * 900_000) for i, b in enumerate(random_bars(n, seed, price, vol))]
    state = world.e.states[symbol]
    state.connected = True
    for name in ("15m", *score.FRAMES):
        state.bars[name] = history.resample(rows, name)
    return rows


def line(made, hours=1, up=0.4, down=0.3, price=100.0, **more):
    return {"hours": hours, "made_ts": made, "until_ts": made + hours * HOUR, "price": price, "low": 98.0, "half_low": 99.0,
            "mid": price, "half_high": 101.0, "high": 102.0, "up": up, "flat": 1 - up - down, "down": down, "band": 0.002,
            **more}  # fmt: skip


@pytest.fixture
def db(tmp_path):
    base = store.connect(tmp_path / "x.db")
    yield base
    base.close()


# --- the forecast record --------------------------------------------------------------------------------------
def test_a_forecast_is_written_once_and_can_never_be_changed_or_removed(db):
    assert forecasts.issue(db, "m", "BTC-PERP", [line(0)], 1000) == 1
    assert forecasts.issue(db, "m", "BTC-PERP", [line(0, up=0.9, down=0.0)], 2000) == 0, "the first word counts"
    for sql in ("UPDATE forecasts SET up = 0.9", "UPDATE forecasts SET low = 1", "UPDATE forecasts SET price = 1",
                "UPDATE forecasts SET made_ts = 5", "DELETE FROM forecasts"):  # fmt: skip
        with pytest.raises(sqlite3.IntegrityError):
            db.execute(sql)
    assert forecasts.mark(db, "BTC-PERP", {HOUR: 101.5}, HOUR) == 1
    for sql in ("UPDATE forecasts SET end = 99", "UPDATE forecasts SET state = 'WAITING'", "DELETE FROM forecasts"):
        with pytest.raises(sqlite3.IntegrityError):
            db.execute(sql)
    [row] = forecasts.read(db)
    assert (row["up"], row["end"], row["state"]) == (0.4, 101.5, "DONE") and forecasts.outcome(row) == 2


def test_a_late_forecast_is_not_written_at_all(db):
    late = forecasts.LATEST_MS
    assert forecasts.issue(db, "m", "BTC-PERP", [line(0)], late + 1) == 0
    assert forecasts.issue(db, "m", "BTC-PERP", [line(0)], -1) == 0, "nor one from the future"
    assert forecasts.issue(db, "m", "BTC-PERP", [line(0)], late) == 1


def test_nothing_is_marked_before_its_time_and_a_missing_price_is_said(db):
    forecasts.issue(db, "m", "BTC-PERP", [line(0), line(0, 4)], 0)
    forecasts.issue(db, "m", "ETH-PERP", [line(0)], 0)
    assert forecasts.mark(db, "BTC-PERP", {HOUR: 100.0, 4 * HOUR: 90.0}, HOUR - 1) == 0
    assert forecasts.mark(db, "BTC-PERP", {HOUR: 100.0, 4 * HOUR: 90.0}, HOUR) == 1, "the 4-hour one is not over"
    assert forecasts.mark(db, "BTC-PERP", {}, 4 * HOUR + forecasts.GIVE_UP_MS) == 0
    assert [r["state"] for r in forecasts.read(db, "hours = 4")] == ["WAITING"]
    forecasts.mark(db, "BTC-PERP", {}, 4 * HOUR + forecasts.GIVE_UP_MS + 1)
    assert [r["state"] for r in forecasts.read(db, "hours = 4")] == ["NO_PRICE"]
    assert [r["state"] for r in forecasts.read(db, "symbol = 'ETH-PERP'")] == ["WAITING"], "prices of one market only"


def test_eighty_of_a_hundred_inside_is_eighty_percent_and_waiting_ones_do_not_count(db):
    for i in range(100):
        forecasts.issue(db, "m", "BTC-PERP", [line(i * HOUR)], i * HOUR)
        forecasts.mark(db, "BTC-PERP", {(i + 1) * HOUR: 101.0 if i < 80 else 103.0}, (i + 1) * HOUR)
    for i in range(100, 130):
        forecasts.issue(db, "m", "BTC-PERP", [line(i * HOUR)], i * HOUR)
    m = forecasts.marks(forecasts.read(db), (0.3, 0.3, 0.4))
    assert (m["done"], m["separate"], m["inside"], m["enough"]) == (100, 100, 0.8, True)


def test_every_mark_is_worked_out_as_by_hand():
    def done(up, flat, down, end, made=0):
        return {**line(made, up=up, down=down), "flat": flat, "end": end, "state": "DONE", "symbol": "a"}

    rows = [done(0.5, 0.3, 0.2, 101.5), done(0.5, 0.3, 0.2, 97.0, HOUR), done(0.1, 0.7, 0.2, 100.1, 2 * HOUR)]
    m = forecasts.marks(rows, (0.2, 0.5, 0.3))
    assert m["right"] == pytest.approx(2 / 3) and m["usual_right"] == pytest.approx(1 / 3)
    assert m["log_loss"] == pytest.approx(-(math.log(0.5) + math.log(0.2) + math.log(0.7)) / 3)
    assert m["usual_log_loss"] == pytest.approx(-(math.log(0.3) + math.log(0.2) + math.log(0.5)) / 3)
    brier = (0.25 + 0.09 + 0.04) + (0.25 + 0.09 + 0.64) + (0.01 + 0.09 + 0.04)
    assert m["brier"] == pytest.approx(brier / 3)
    assert m["inside"] == pytest.approx(2 / 3) and m["inside_half"] == pytest.approx(1 / 3)
    assert m["width"] == pytest.approx(0.04) and m["range_score"] == pytest.approx(0.04 + 10 * 0.01 / 3)
    assert m["error"] == pytest.approx((0.015 + 0.03 + 0.001) / 3) and m["median_error"] == pytest.approx(0.015)
    assert m["table"] == [[0, 0, 0], [0, 1, 0], [1, 0, 1]] and m["balanced"] == pytest.approx(2 / 3)
    assert sum(b["count"] for b in m["bands"]) == 9
    assert forecasts.marks([], (1, 0, 0)) == {"done": 0, "separate": 0, "enough": False}


def test_forecasts_that_overlap_count_once():
    def rows(hours, n):
        return [{"symbol": "a", "made_ts": i * HOUR, "until_ts": (i + hours) * HOUR} for i in range(n)]

    assert forecasts.apart(rows(24, 48)) == 2 and forecasts.apart(rows(1, 48)) == 48 and forecasts.apart([]) == 0
    two = [*rows(24, 24), *({**r, "symbol": "b"} for r in rows(24, 24))]
    assert forecasts.apart(two) == 2, "each market counts for itself"


def test_the_duel_uses_only_the_same_moments(db):
    for i in range(40):
        made = i * 12 * HOUR
        forecasts.issue(db, "old", "BTC-PERP", [line(made, up=0.3, down=0.4)], made)
        if i >= 10:
            forecasts.issue(db, "new", "BTC-PERP", [line(made, up=0.6, down=0.2)], made)
        forecasts.mark(db, "BTC-PERP", {made + HOUR: 101.0}, made + HOUR)
    d = forecasts.duel(forecasts.read(db), "old", "new", 0)
    assert (d["moments"], d["separate"], d["days"]) == (30, 30, 15) and d["lead"] == pytest.approx(math.log(2))
    assert d["low"] == pytest.approx(d["high"]) == pytest.approx(math.log(2))
    assert forecasts.duel(forecasts.read(db), "old", "new", 39 * 12 * HOUR)["moments"] == 1
    assert forecasts.duel([], "old", "new", 0)["lead"] is None


# --- the three-part forecast ------------------------------------------------------------------------------------
@pytest.mark.parametrize("model", [three_way.TABLE, three_way.TREES])
@pytest.mark.parametrize("symbol", ["BTC-PERP", "XAU-PERP"])
def test_a_forecast_hangs_together_and_never_uses_later_candles(w, model, symbol):  # noqa: F811
    until = w.now - w.now % DAY
    fill(w, symbol, until, price=3000.0, vol=5.0)
    state = w.e.states[symbol]
    hourly = state.bars["1h"]
    frames = {f: to_series(state.bars[f]) for f in score.FRAMES}
    market, costs = three_way.market_of(symbol), state.inst.costs
    made = three_way.forecast(to_series(hourly), frames, market, costs, model)
    assert [x["hours"] for x in made] == [1, 4, 24] and all(three_way.sound(x) for x in made)
    assert all(x["made_ts"] == until and x["until_ts"] == until + x["hours"] * HOUR for x in made)
    wide = [x["high"] - x["low"] for x in made]
    assert wide == sorted(wide), "more time, wider range"
    # Twenty wild candles that come later change nothing about what was said before.
    later = [Bar(until + i * HOUR, 9e3, 9.9e3, 8e3, 9e3, 1.0) for i in range(20)]
    after = {f: to_series([*state.bars[f], *(replace(b, ts=until + i * TIMEFRAMES[f]) for i, b in enumerate(later))])
             for f in score.FRAMES}  # fmt: skip
    again = three_way.forecast(to_series(hourly), after, market, costs, model)
    assert again == made


def test_a_forecast_without_enough_candles_is_declined():
    s = to_series([replace(b, ts=i * HOUR) for i, b in enumerate(random_bars(60))])
    assert three_way.forecast(s, {}, "gold", BTC.costs, three_way.TABLE) is None
    good = line(0)
    assert three_way.sound(good)
    for bad in ({"up": 0.9}, {"low": 99.5}, {"up": float("nan")}, {"low": -1.0}, {"band": float("inf")}, {"mid": 110.0}):
        assert not three_way.sound({**good, **bad}), bad


def test_local_learning_uses_nothing_after_its_moment():
    bars = [replace(b, ts=i * HOUR) for i, b in enumerate(random_bars(3000, 5))]
    until = 2700 * HOUR
    wild = [replace(b, close=b.close * 9, high=b.high * 9) if b.ts >= until else b for b in bars]
    assert three_way.tables(to_series(bars), until) == three_way.tables(to_series(wild), until)
    with pytest.raises(ValueError, match="Too little history"):
        three_way.tables(to_series(bars[:900]), until)


def test_the_engine_writes_marks_and_declines_by_itself(w):  # noqa: F811
    hour = w.now - w.now % HOUR
    fill(w, "BTC-PERP", hour)
    w.e.duties.issue_forecasts(w.now)
    rows = forecasts.read(w.e.db)
    assert {(r["model"], r["hours"], r["state"]) for r in rows} == {
        (m, h, "WAITING") for m in (three_way.TABLE, three_way.TREES) for h in (1, 4, 24)
    }
    w.e.duties.issue_forecasts(w.now)
    assert len(forecasts.read(w.e.db)) == 6, "once per candle"
    # One hour later the 1-hour forecasts are over, and new ones are written.
    w.advance(HOUR)
    close = 61_234.5
    for f in ("15m", *score.FRAMES):
        rows = w.e.states["BTC-PERP"].bars[f]
        step = TIMEFRAMES[f]
        while rows[-1].ts + 2 * step <= hour + HOUR:
            rows.append(Bar(rows[-1].ts + step, rows[-1].close, close, rows[-1].close, close, 1.0))
    w.e.duties.issue_forecasts(w.now)
    done = forecasts.read(w.e.db, "state = 'DONE'")
    assert {(r["hours"], r["end"]) for r in done} == {(1, close)} and len(done) == 2
    assert len(forecasts.read(w.e.db)) == 12


def test_gold_is_not_forecast_while_its_market_is_closed(w):  # noqa: F811
    w.clock[0] += 3 * DAY + 2000  # Saturday
    fill(w, "XAU-PERP", price=3000.0, vol=4.0)
    assert not gold_market_open(w.now)
    w.e.duties.issue_forecasts(w.now)
    rows = forecasts.read(w.e.db)
    assert {r["state"] for r in rows} == {"DECLINED"} and {r["why"] for r in rows} == {"The main gold market is closed."}


def test_no_forecast_is_made_up_afterwards_for_the_time_the_app_was_closed(w):  # noqa: F811
    w.clock[0] += forecasts.LATEST_MS + 1 - w.now % HOUR if w.now % HOUR <= forecasts.LATEST_MS else 0
    fill(w, "BTC-PERP")
    w.e.duties.issue_forecasts(w.now)
    assert forecasts.read(w.e.db) == []


# --- followed signals -------------------------------------------------------------------------------------------
def signal(name="s1", ts=0, **more):
    return Setup(name, "BTC-PERP", "4h", "smart_breakout", Side.LONG, ts, ts + H4, 100.0, 90.0, None, "x", 3.0, **more)


def test_a_signal_is_followed_to_its_end_and_then_stays_as_it_is(w):  # noqa: F811
    fill(w, "BTC-PERP", w.now - w.now % H4, price=100.0, vol=0.3)
    a = w.e.analysis("BTC-PERP", "4h")
    at = int(a.context.s.ts[-90]) + H4
    entry = float(a.context.s.close[-90])
    s = replace(signal(ts=at), entry=entry, stop=entry * 0.98, trail=0.0, half=0.0)
    shadow.write(w.e.db, s, 1.0, shadow.TREND, "test", ("OPEN_TRADES", "3 of 3 trades are open."))
    shadow.write(w.e.db, replace(s, entry=1.0), 9.0, shadow.RANGE, "test", ("", ""))
    shadow.follow(w.e.db, "BTC-PERP", "4h", a.context, BTC.costs)
    [row] = w.e.db.execute("SELECT * FROM signals").fetchall()
    assert row["state"] == "DONE" and row["entry"] == entry and row["exit_ts"] > at and row["r"] < 1.0
    for sql in ("UPDATE signals SET r = 5", "DELETE FROM signals", "UPDATE signals SET market = 'range'"):
        with pytest.raises(sqlite3.IntegrityError):
            w.e.db.execute(sql)
    [reason] = shadow.skipped(w.e.db)
    assert (reason["blocker"], reason["seen"], reason["done"]) == ("OPEN_TRADES", 1, 1)


def test_a_signal_whose_candles_are_gone_or_not_there_yet(w):  # noqa: F811
    fill(w, "BTC-PERP", w.now - w.now % H4, price=100.0, vol=0.3)
    ctx = w.e.analysis("BTC-PERP", "4h").context
    last = int(ctx.s.ts[-1]) + H4
    for name, ts in (("old", 5), ("newest", last), ("later", last + H4)):
        shadow.write(w.e.db, signal(name, ts), 1.0, shadow.TREND, "test", ("", ""))
    assert shadow.follow(w.e.db, "BTC-PERP", "4h", ctx, BTC.costs) == 0
    found = {r["id"]: r["state"] for r in w.e.db.execute("SELECT id, state FROM signals")}
    assert found == {"old": "LOST", "newest": "WAITING", "later": "WAITING"}


def test_the_stricter_idea_needs_time_trades_and_a_clear_lead(db):
    def put(i, r, market):
        db.execute(
            "INSERT INTO signals VALUES (?,?,'4h','smart_breakout','long',?,1,1,1,0,0,3,?,'t','','','DONE',?,?,'STOP')",
            (f"s{i}", ("BTC-PERP", "ETH-PERP")[i % 2], i * 8 * HOUR, market, r, i * 8 * HOUR + HOUR),
        )

    rng = np.random.default_rng(4)
    for i in range(400):
        sideways = i % 3 == 0
        put(i, float(rng.normal(-0.5 if sideways else 0.5, 0.6)), shadow.RANGE if sideways else shadow.TREND)
    good = shadow.compare(db, 400 * 8 * HOUR)
    assert good["ready"] and good["champion"]["trades"] == 400 and good["challenger"]["trades"] < 300
    assert good["lead_low"] > 0
    assert not shadow.compare(db, 80 * DAY)["ready"], "too early"
    db2 = sqlite3.connect(":memory:")
    db2.row_factory = sqlite3.Row
    db2.executescript(shadow.SCHEMA)
    empty = shadow.compare(db2, DAY)
    assert empty["days"] == 0 and not empty["ready"] and empty["champion"]["win_rate"] is None


def test_one_trade_per_market_at_a_time():
    rows = [{"id": str(i), "symbol": s, "ts": t, "exit_ts": e, "r": 1.0}
            for i, (s, t, e) in enumerate([("a", 0, 10), ("a", 5, 8), ("b", 5, 9), ("a", 10, 12)])]  # fmt: skip
    assert [r["id"] for r in shadow.one_by_one(rows)] == ["0", "2", "3"]


def test_the_state_of_the_market():
    assert shadow._state(0.5, 0.99, 9.0) == shadow.STRESSED and shadow._state(0.5, 0.5, 9.0) == shadow.TREND
    assert shadow._state(0.25, 0.5, 3.0) == shadow.BREAKOUT and shadow._state(0.1, 0.5, 9.0) == shadow.RANGE
    assert shadow._state(0.25, 0.5, 9.0) == shadow.UNKNOWN and shadow._state(float("nan"), 0.5, 9.0) == shadow.UNKNOWN


def test_the_stricter_idea_cannot_be_switched_on_before_it_is_proven(w):  # noqa: F811
    r = w.do("UPDATE_SETTINGS", changes={"skip_range": True})
    assert not r["ok"] and "Not proven" in r["error"] and not w.e.settings.skip_range
    assert w.do("UPDATE_SETTINGS", changes={"skip_range": False})["ok"]


# --- models -----------------------------------------------------------------------------------------------------
def test_only_the_owner_promotes_and_only_after_the_test(w):  # noqa: F811
    db = w.e.db
    assert registry.one(db, registry.CHAMPION) == three_way.TABLE and registry.one(db, registry.CHALLENGER) == three_way.TREES
    r = w.do("PROMOTE_MODEL", name=three_way.TREES)
    assert not r["ok"] and "Not proven yet" in r["error"]
    with pytest.raises(registry.RegistryError, match="Only the challenger"):
        registry.promote(db, three_way.TABLE, True, 1)
    registry.add(db, "local-a", {"x": 1}, {"name": "a"}, 1)
    assert registry.one(db, registry.WAITING) == "local-a", "one challenger at a time"
    registry.promote(db, three_way.TREES, True, 2)
    assert registry.one(db, registry.CHAMPION) == three_way.TREES and registry.one(db, registry.CHALLENGER) == "local-a"
    assert w.do("MODEL_BACK")["model"] == three_way.TABLE
    assert registry.one(db, registry.CHAMPION) == three_way.TABLE
    assert w.do("DROP_CHALLENGER")["ok"] and registry.one(db, registry.CHALLENGER) is None
    assert not w.do("DROP_CHALLENGER")["ok"]
    assert len(registry.listed(db)["moves"]) >= 5


def test_a_model_changed_outside_the_app_is_not_used(w):  # noqa: F811
    registry.add(w.e.db, "local-b", {"x": 1}, {}, 1)
    assert registry.body_of(w.e.db, "local-b") == {"x": 1} and registry.body_of(w.e.db, three_way.TABLE) is None
    w.e.db.execute("UPDATE models SET body = '{\"x\": 2}' WHERE id = 'local-b'")
    with pytest.raises(registry.RegistryError, match="changed outside"):
        registry.body_of(w.e.db, "local-b")
    w.e.db.execute("UPDATE models SET state = 'RETIRED' WHERE id = ?", (three_way.TABLE,))
    w.e.db.execute("UPDATE models SET state = 'CHAMPION' WHERE id = 'local-b'")
    fill(w)
    w.e.duties.issue_forecasts(w.now)
    rows = forecasts.read(w.e.db, "model = 'local-b'")
    assert {r["state"] for r in rows} == {"DECLINED"} and "changed outside" in w.e.duties.forecast_note


async def test_monthly_learning_makes_a_model_that_works_and_waits_its_turn(w, monkeypatch):  # noqa: F811
    bars = [replace(b, ts=(i + 1) * 900_000) for i, b in enumerate(random_bars(400 * 96, 9, 60_000.0, 90.0))]
    bars = [replace(b, ts=b.ts - b.ts % 900_000 + w.now - w.now % DAY - 401 * DAY) for b in bars]
    monkeypatch.setattr(history, "load", lambda _, symbol: bars if symbol == "BTC-PERP" else [])
    assert (
        "Made local-" in await w.e.duties._job_learn(w.now) and await w.e.duties._job_learn(w.now) == "Already learned today."
    )
    name = registry.one(w.e.db, registry.WAITING)
    learned = registry.body_of(w.e.db, name)
    fill(w)
    a = w.e.analysis("BTC-PERP", "1h")
    mine = three_way.forecast(a.context.s, a.context.frames, "BTC", BTC.costs, name, learned)
    usual = three_way.forecast(a.context.s, a.context.frames, "BTC", BTC.costs, three_way.TABLE)
    assert mine and all(three_way.sound(x) for x in mine) and mine != usual
    gold = three_way.forecast(a.context.s, a.context.frames, "gold", BTC.costs, name, learned)
    assert gold == three_way.forecast(a.context.s, a.context.frames, "gold", BTC.costs, three_way.TABLE), (
        "gold was not learned"
    )
    monkeypatch.setattr(history, "load", lambda *_: [])
    assert "Nothing to learn from" in await w.e.duties._job_learn(w.now)


# --- jobs -------------------------------------------------------------------------------------------------------
def make_keeper(db, run, now=0):
    return keeper.Keeper(db, (keeper.Job("a", "A", "x", DAY, run),), now)


async def test_a_job_that_fails_comes_back_later_and_later(db):
    clock, good = [0], [False]

    async def run(_):
        if not good[0]:
            raise ValueError("disk full")
        return "fine"

    k = make_keeper(db, run)
    assert k.due(0) is None and k.due(keeper.FIRST_WAIT).name == "a"
    waits = []
    for _ in range(8):
        assert not await k.work(k.jobs["a"], lambda: clock[0])
        waits.append((k.listed()[0]["due_ts"] - clock[0]) // keeper.MINUTE)
        assert k.listed()[0]["note"] == "disk full"
    assert waits == [10, 20, 40, 80, 160, 320, 360, 360]
    good[0] = True
    assert await k.work(k.jobs["a"], lambda: clock[0])
    row = k.listed()[0]
    assert (row["fails"], row["note"], row["due_ts"], row["running"]) == (0, "fine", DAY, False)


async def test_a_job_cut_off_by_a_crash_runs_again_soon_after_the_start(db):
    async def run(_):
        return "x"

    k = make_keeper(db, run)
    db.execute("UPDATE jobs SET started_ts = 500, due_ts = 400")
    again = make_keeper(db, run, 1000)
    assert again.listed()[0]["started_ts"] is None and again.due(1000) is None
    assert again.due(1000 + keeper.FIRST_WAIT).name == "a"
    k.running = "a"
    with pytest.raises(ValueError, match="Another job"):
        await k.work(k.jobs["a"], lambda: 0)


async def test_the_apps_own_jobs_all_run(w):  # noqa: F811
    d = w.e.duties
    for job in d.keeper.jobs.values():
        assert await d.keeper.work(job, lambda: w.now), d.keeper.listed()
    notes = {j["name"]: j["note"] for j in d.keeper.listed()}
    assert "add up" in notes["check"] or "adds up" in notes["check"]
    assert "No challenger has proven itself yet." in notes["review"] and "Nothing to learn" in notes["learn"]
    assert len(backup.listed(w.e.folder)) == 1
    with pytest.raises(ValueError, match="no such job"):
        d.run("format-disk")
    assert w.e.db.execute("SELECT COUNT(*) FROM reviews").fetchone()[0] == 1


async def test_the_daily_check_finds_a_trade_that_does_not_add_up(w):  # noqa: F811
    from tests.test_engine import funded

    mid, _ = funded(w)
    w.advance(1000)
    w.price("DEMO-GOLD", mid - 11)
    w.e._watch_trades(w.now)
    assert "whole" in await w.e.duties._job_check(0)
    w.e.db.execute("UPDATE trades SET gross = '55'")
    with pytest.raises(ValueError, match="do not add up: PRACTICE"):
        await w.e.duties._job_check(0)


async def test_paused_jobs_wait(w, monkeypatch):  # noqa: F811
    async def soon(_):
        ran[0] += 1
        if ran[0] > 2:
            raise asyncio.CancelledError

    ran = [0]
    monkeypatch.setattr("marketmind.engine.duties.asyncio.sleep", soon)
    w.do("UPDATE_SETTINGS", changes={"jobs_paused": True})
    w.advance(DAY)
    with pytest.raises(asyncio.CancelledError):
        await w.e.duties.keep()
    assert all(j["good_ts"] is None for j in w.e.duties.keeper.listed())
    ran[0] = 0
    w.do("UPDATE_SETTINGS", changes={"jobs_paused": False})
    with pytest.raises(asyncio.CancelledError):
        await w.e.duties.keep()
    assert sum(j["good_ts"] is not None for j in w.e.duties.keeper.listed()) == 2


# --- the small challenge account --------------------------------------------------------------------------------
def crypto_signal(w, name="c1", symbol="BTC-PERP", entry=60_000.0, **more):  # noqa: F811
    w.do("UPDATE_SETTINGS", changes={"crypto_paper_trading": True})
    fill(w, symbol, price=entry, vol=entry / 800)
    state = w.e.states[symbol]
    state.book.state = "SYNCED"
    w.price(symbol, entry, "0.2")
    w.e.setups[name] = Setup(name, symbol, "4h", "smart_breakout", Side.LONG, w.now, w.now + H4, entry, entry * 0.99, None,
                             "x", 3.0, **more)  # fmt: skip
    return w.e.setups[name]


def test_the_challenge_has_its_own_money_trades_and_risk(w, monkeypatch):  # noqa: F811
    monkeypatch.setattr(w.e, "system_errors", lambda _: ())
    monkeypatch.setattr(w.e, "_health", lambda *_: (True, ""), raising=False)
    assert w.do("BEGIN_CHALLENGE")["ok"] and w.e.settings.challenge_on
    assert w.e.ledger.balance(LedgerName.CHALLENGE) == 20 and w.e.ledger.balance(LedgerName.PAPER) == 0
    assert not w.do("BEGIN_CHALLENGE")["ok"]
    for kind in ("DEPOSIT", "WITHDRAWAL"):
        assert "hide how it really went" in w.do("ADD_ENTRY", ledger="CHALLENGE", kind=kind, amount="5")["error"]
    setup = crypto_signal(w)
    verdict = w.e.judge(setup, w.now, LedgerName.CHALLENGE)
    assert verdict.size.risk_budget == D("0.2"), "1% of 20 dollars"
    assert w.do("UPDATE_SETTINGS", changes={"challenge_risk_pct": "2"})["ok"]
    assert w.e.judge(setup, w.now, LedgerName.CHALLENGE).size.risk_budget == D("0.4")
    assert not w.do("UPDATE_SETTINGS", changes={"challenge_risk_pct": "2.1"})["ok"], "never more, whatever the goal"


@pytest.mark.parametrize("risk", ["0.5", "1", "2"])
def test_the_challenge_has_room_for_one_trade_at_its_own_risk(w, monkeypatch, risk):  # noqa: F811
    """At 2% every trade was once refused without a word, because linked markets may only risk 1% together."""
    monkeypatch.setattr(w.e, "system_errors", lambda _: ())
    w.do("BEGIN_CHALLENGE")
    assert w.do("UPDATE_SETTINGS", changes={"challenge_risk_pct": risk, "max_group_risk_pct": "1", "max_open_risk_pct": "1"})[
        "ok"
    ]
    own, shared = w.e.limits_for(LedgerName.CHALLENGE), w.e.limits_for(LedgerName.PAPER)
    assert own.risk_per_trade_pct == D(risk) and own.max_group_risk_pct == own.max_open_risk_pct == max(D(1), D(risk))
    assert shared is w.e.settings and shared.max_group_risk_pct == 1, "the other accounts keep their limits"
    alike = {"risk_per_trade_pct", "max_group_risk_pct", "max_open_risk_pct"}
    assert own.model_dump(exclude=alike) == shared.model_dump(exclude=alike)
    verdict = w.e.judge(crypto_signal(w), w.now, LedgerName.CHALLENGE)
    assert {"GROUP_RISK", "OPEN_RISK"} & {x.code for x in verdict.checks if x.passed}
    assert not {x.code for x in verdict.checks if not x.passed} & {"GROUP_RISK", "OPEN_RISK", "SIZE"}
    assert verdict.size.ok and verdict.size.loss_at_stop <= 20 * D(risk) / 100


def test_a_signal_the_challenge_leaves_out_says_why(w, monkeypatch):  # noqa: F811
    monkeypatch.setattr(w.e, "system_errors", lambda _: ())
    monkeypatch.setattr(w.e, "_sideways", lambda _: False)
    w.do("BEGIN_CHALLENGE")
    setup = crypto_signal(w)
    assert w.e.challenge_refusal is None
    w.e._auto_trade(w.now, for_challenge=True)
    first = w.e.judge(setup, w.now, LedgerName.CHALLENGE).primary
    assert first is not None and w.e.broker.open_trades() == []
    assert w.e.challenge_refusal == {"ts": w.now, "what": "Bitcoin perpetual (OKX), 4h", "text": first.message}


def test_reaching_the_goal_or_running_empty_ends_it(w):  # noqa: F811
    for result, ending in (("85", "REACHED"), ("-19", "EMPTY")):
        assert w.do("BEGIN_CHALLENGE")["ok"]
        assert w.e.ledger.balance(LedgerName.CHALLENGE) == 20, "what was left does not come along"
        w.e.settle_challenge(LedgerName.CHALLENGE, w.now)
        assert challenge.current(w.e.db)
        w.e.ledger.post(LedgerName.CHALLENGE, Kind.TRADE_PNL, D(result), w.now)
        w.e.settle_challenge(LedgerName.PAPER, w.now)
        assert challenge.current(w.e.db), "another account does not end it"
        w.e.settle_challenge(LedgerName.CHALLENGE, w.now)
        assert challenge.current(w.e.db) is None and challenge.past(w.e.db)[0]["ending"] == ending
    assert w.do("BEGIN_CHALLENGE", start="50", goal="60")["ok"] and w.do("END_CHALLENGE")["ok"]
    assert not w.e.settings.challenge_on and not w.do("END_CHALLENGE")["ok"]
    for start, goal in (("50", "50"), ("4", "100"), ("20", "nan"), ("2000", "3000")):
        assert not w.do("BEGIN_CHALLENGE", start=start, goal=goal)["ok"]
    assert len(challenge.past(w.e.db)) == 3


def test_a_new_start_covers_a_balance_below_zero(db):
    book = LedgerBook(db)
    challenge.begin(db, book, D(20), D(100), 1)
    book.post(LedgerName.CHALLENGE, Kind.TRADE_PNL, D(-21), 2)
    assert "over" in challenge.settle(db, book, 0, 3) and challenge.settle(db, book, 0, 4) == ""
    challenge.begin(db, book, D(20), D(100), 5)
    assert book.balance(LedgerName.CHALLENGE) == 20


def test_the_measured_truth_about_twenty_to_a_hundred():
    m = challenge.measured()
    small = [p for p in m["plans"] if p["risk"] <= 2]
    assert small and all(p["reached"] == 0 for p in small), "never in five years at a sensible risk"
    assert all(p["reached"] / p["days"] <= m["fair_limit"] + 0.03 for p in m["bold"])
    assert all(p["empty"] > p["reached"] for p in m["bold"]), "losing it all was always more likely"
    assert challenge.smallest("BTC-PERP", 60_000, 0.02) == pytest.approx(
        float(BTC.min_volume * BTC.contract_size) * 60_000 * 0.02
    )


# --- backups and older records ------------------------------------------------------------------------------------
def test_a_backup_brings_everything_back_at_the_next_start(w, tmp_path):  # noqa: F811
    w.do("ADD_ENTRY", ledger="PAPER", kind="DEPOSIT", amount="100")
    made = backup.daily(w.e.folder, w.now)
    w.do("ADD_ENTRY", ledger="PAPER", kind="DEPOSIT", amount="900")
    assert not w.do("CHOOSE_BACKUP", name="../marketmind.db")["ok"]
    assert w.do("CHOOSE_BACKUP", name=made.name)["ok"] and backup.note(w.e.folder)["waiting"]
    assert w.do("CANCEL_RESTORE")["ok"] and not backup.note(w.e.folder)["waiting"]
    assert w.do("CHOOSE_BACKUP", name=made.name)["ok"]
    assert w.e.ledger.balance(LedgerName.PAPER) == 1000, "nothing changes while the app runs"
    w.e.db.close()
    w.e.market_db.close()
    again = Engine(w.e.folder, online=False)
    assert again.ledger.balance(LedgerName.PAPER) == 100 and again.ledger.verify(LedgerName.PAPER)
    assert any("put back" in n["text"] for n in again.notices)
    kept = next(f for f in backup.folder_of(w.e.folder).glob("before-restore-*.db"))
    look = sqlite3.connect(kept)
    assert look.execute("SELECT SUM(CAST(amount AS REAL)) FROM ledger WHERE ledger='PAPER'").fetchone()[0] == 1000
    look.close()
    again.db.close()
    again.market_db.close()


def test_a_locked_copy_needs_its_password(tmp_path):
    store.connect(tmp_path / "marketmind.db").close()
    raw = backup.daily(tmp_path, 0).read_bytes()
    locked = backup.lock(raw, "correct horse")
    assert b"SQLite" not in locked and locked != backup.lock(raw, "correct horse")
    for password, body in (("wrong horse", locked), ("correct horse", locked[:-1]), ("correct horse", locked[:40])):
        with pytest.raises(backup.BackupError, match="password is wrong"):
            backup.lay_ready_bytes(tmp_path, body, password)
    assert not (tmp_path / backup.READY).exists()
    assert backup.lay_ready_bytes(tmp_path, locked, "correct horse")["version"] == store.VERSION
    with pytest.raises(backup.BackupError, match="8 characters"):
        backup.lock(raw, "short")


def test_a_damaged_or_foreign_file_is_never_put_back(tmp_path):
    store.connect(tmp_path / "marketmind.db").close()
    good = backup.daily(tmp_path, 0).read_bytes()
    other = tmp_path / "other.db"
    db = sqlite3.connect(other)
    db.execute("CREATE TABLE x(a)")
    db.commit()
    db.close()
    for body in (b"", b"hello", good[: len(good) // 2], other.read_bytes()):
        with pytest.raises(backup.BackupError):
            backup.lay_ready_bytes(tmp_path, body, "")
    (tmp_path / backup.READY).write_bytes(b"half written")
    assert "damaged, so nothing was changed" in backup.put_back(tmp_path) and not (tmp_path / backup.READY).exists()
    assert backup.look(tmp_path / "marketmind.db")
    assert backup.put_back(tmp_path) == ""


def test_damaged_records_are_set_aside_and_replaced(tmp_path):
    store.connect(tmp_path / "marketmind.db").close()
    made = backup.daily(tmp_path, 0)
    (tmp_path / "marketmind.db").write_bytes(b"SQLite format 3\0" + b"\x07" * 9000)
    with pytest.raises((RuntimeError, sqlite3.DatabaseError)):
        store.connect(tmp_path / "marketmind.db")
    backup.lay_ready(tmp_path, made.name)
    assert "put back" in backup.put_back(tmp_path)
    store.connect(tmp_path / "marketmind.db").close()
    assert list(backup.folder_of(tmp_path).glob("*.damaged"))


def test_only_daily_copies_are_cleared_away(tmp_path):
    store.connect(tmp_path / "marketmind.db").close()
    keep = backup.folder_of(tmp_path) / "before-version-5.db"
    keep.write_bytes(b"x")
    for day in range(20):
        backup.daily(tmp_path, day * DAY)
    names = sorted(f.name for f in backup.folder_of(tmp_path).glob("daily-*.db"))
    assert len(names) == backup.KEEP and names[0].startswith("daily-1970-01-07") and keep.exists()


def test_an_older_database_is_copied_before_it_changes_and_a_newer_one_is_refused(tmp_path):
    path = tmp_path / "marketmind.db"
    db = store.connect(path)
    db.execute("INSERT INTO settings VALUES (1, ?)", (json.dumps({"risk_per_trade_pct": "1", "gone_since_5": 1}),))
    db.execute("PRAGMA user_version = 0")
    db.close()
    db = store.connect(path)
    s = store.load_settings(db)
    assert s.risk_per_trade_pct == 1 and s.setup_done, "an owner from before is not asked again"
    copy = backup.folder_of(tmp_path) / "before-version-5.db"
    assert backup.look(copy)["version"] == 0
    db.execute("PRAGMA user_version = 6")
    db.close()
    with pytest.raises(RuntimeError, match="newer MarketMind"):
        store.connect(path)


def test_the_first_questions_set_a_careful_start(w):  # noqa: F811
    answers = {"language": "ur", "watchlist": ["XAU-PERP", "ETH-PERP", "ETH-PERP"], "balance": "500", "desktop_notices": True,
               "auto_paper": True}  # fmt: skip
    assert not w.e.settings.setup_done and w.do("FIRST_RUN", **answers)["ok"]
    s = w.e.settings
    assert (s.language, s.watchlist, s.setup_done, s.auto_paper) == ("ur", ("XAU-PERP", "ETH-PERP"), True, True)
    assert s.risk_per_trade_pct == D("0.25") and s.max_daily_loss_pct == 1 and s.crypto_paper_trading
    assert w.e.ledger.balance(LedgerName.PAPER) == 500
    assert w.do("FIRST_RUN", **answers)["ok"] and w.e.ledger.balance(LedgerName.PAPER) == 500, "never paid in twice"
    for bad in ({"watchlist": []}, {"balance": "1"}, {"language": "fr"}, {"watchlist": ["DEMO-GOLD"]}):
        assert not w.do("FIRST_RUN", **{**answers, **bad})["ok"]
