"""Feeds: OKX messages, the MT5 stand-in, the weekly report, history checks, recorder, research and forecast."""

import sqlite3
from dataclasses import replace
from types import SimpleNamespace

import httpx
import numpy as np
import pyarrow.parquet as pq
import pytest
from hypothesis import given
from hypothesis import strategies as st

from marketmind.core.instruments import INSTRUMENTS
from marketmind.core.types import TIMEFRAMES, Availability, Bar, Direction, Reading
from marketmind.data import cftc, history, mt5_readonly
from marketmind.data.demo import DemoFeed
from marketmind.data.okx import OkxError, OkxFeed, OkxRest, parse_liquidations
from marketmind.data.recorder import Recorder
from marketmind.engine.market import MarketState
from marketmind.evidence.readings import CATEGORIES, combine
from marketmind.research import backtest, forecast, stats
from marketmind.strategy.signals import Params, Side, Signal
from tests.helpers import START, STEP, random_bars

A = Availability


def feed():
    state = MarketState(INSTRUMENTS["XAU-PERP"])
    state.connected = True
    return OkxFeed(state, OkxRest(httpx.AsyncClient())), state


def book(action, prev, seq, bids, asks, ts=START):
    row = {"bids": bids, "asks": asks, "ts": str(ts), "seqId": seq, "prevSeqId": prev, "checksum": 0}
    return {"arg": {"channel": "books"}, "action": action, "data": [row]}


def test_okx_book_message_flow():
    f, state = feed()
    assert f.handle(book("snapshot", -1, 5, [["3600.5", "31028", "0", "39"]], [["3600.6", "13111", "0", "11"]]))
    assert str(state.quote.bid) == "3600.5" and state.book.bids[3600.5] == pytest.approx(31.028)
    assert f.handle(book("update", 5, 9, [["3600.5", "0", "0", "0"], ["3600.4", "5", "0", "1"]], []))
    assert str(state.quote.bid) == "3600.4"
    assert f.handle(book("update", 9, 9, [], []))
    assert not f.handle(book("update", 8, 12, [], []))
    assert state.status("book", START)[0] is A.INVALID


def test_okx_trades_errors_and_reconnect():
    f, state = feed()
    row = {"tradeId": "7", "px": "3600.6", "sz": "38", "side": "buy", "ts": str(START)}
    assert f.handle({"arg": {"channel": "trades"}, "data": [row]})
    assert state.flow.trades[0].qty == pytest.approx(0.038)
    with pytest.raises(OkxError):
        f.handle({"arg": {"channel": "trades"}, "data": [{**row, "side": "?"}]})
    with pytest.raises(OkxError):
        f.handle({"event": "error", "msg": "bad"})
    state.lost_connection("gone")
    assert state.status("funding", START) == (A.NOT_CONNECTED, "gone")


async def test_missed_trades_restart_the_running_delta():
    def rows(ids):
        return [{"tradeId": str(i), "px": "3600", "sz": "1", "side": "buy", "ts": str(START + i)} for i in ids]

    pages = [rows(range(1, 11)), rows(range(8, 15)), rows(range(40, 50))]

    def answer(_):
        return httpx.Response(200, json={"code": "0", "data": pages.pop(0)})

    async with httpx.AsyncClient(transport=httpx.MockTransport(answer)) as client:
        state = MarketState(INSTRUMENTS["XAU-PERP"])
        f = OkxFeed(state, OkxRest(client))
        await f._seed_trades()
        await f._seed_trades()
        assert len(state.flow.trades) == 14, "overlap is joined without repeats"
        await f._seed_trades()
        assert len(state.flow.trades) == 10 and state.flow.started_ts == START + 40


def test_liquidation_sides():
    d = [{"details": [{"ts": "2", "bkPx": "10", "sz": "1000", "posSide": "long", "side": "sell"},
                      {"ts": "1", "bkPx": "11", "sz": "2000", "posSide": "net", "side": "buy"}]}]  # fmt: skip
    a, b = parse_liquidations(d, 0.001)
    assert (a.ts, a.long, a.qty) == (1, False, 2.0) and b.long


def test_candle_rules():
    _, state = feed()
    bars = random_bars(200)
    now = bars[-1].ts + STEP + 1000
    state.merge_bars("15m", bars, now)
    assert state.bars_status("15m", now)[0] is A.VERIFIED
    state.merge_bars("15m", [replace(bars[-1], close=bars[-1].low, closed=False)], now)
    assert state.bars["15m"][-1] == bars[-1], "a closed candle is never reopened"
    state.merge_bars("15m", [replace(bars[-1], high=-1)], now)
    assert state.bars["15m"][-1] == bars[-1], "an impossible candle is ignored"
    assert state.bars_status("15m", now + 2 * STEP)[0] is A.STALE
    del state.bars["15m"][-10]
    assert state.bars_status("15m", now)[0] is A.INVALID


def test_unsupported_data_says_so():
    state = MarketState(INSTRUMENTS["XAUUSD"])
    status, text = state.status("book", START)
    assert status is A.NOT_SUPPORTED and "does not exist" in text


ROW = {"time": 0, "open": 3000.0, "high": 3001.0, "low": 2999.0, "close": 3000.5, "tick_volume": 10}


class FakeTerminal:
    TIMEFRAME_M1, TIMEFRAME_M5, TIMEFRAME_M15, TIMEFRAME_H1, TIMEFRAME_H4, TIMEFRAME_D1 = 1, 5, 15, 60, 240, 1440

    def __init__(self, trade_allowed=False, symbol=True, login=True):
        self.trade_allowed, self.symbol, self.login = trade_allowed, symbol, login
        self.closed = False
        self.tick = None
        self.now = START

    def initialize(self, **_):
        return self.login

    def shutdown(self):
        self.closed = True

    def account_info(self):
        return SimpleNamespace(trade_allowed=self.trade_allowed)

    def symbol_select(self, *_):
        return self.symbol

    def symbol_info(self, _):
        return SimpleNamespace(
            trade_contract_size=10.0, volume_step=0.1, volume_min=0.1, volume_max=20.0, point=0.01, digits=2
        )

    def symbol_info_tick(self, _):
        return self.tick

    def copy_rates_from_pos(self, _, timeframe, start, count):
        step = timeframe * 60
        last = (self.now + 7_200_000) // 1000 // step * step
        return [{**ROW, "time": last - i * step} for i in reversed(range(count))]


def mt5(monkeypatch, terminal, password="secret"):  # pragma: allowlist secret
    monkeypatch.setattr(mt5_readonly.keyring, "get_password", lambda *_: password)
    state = MarketState(INSTRUMENTS["XAUUSD"])
    return mt5_readonly.Mt5Feed(state, 1, "Broker", "XAUUSD", terminal), state


def test_mt5_refuses_an_account_that_can_trade(monkeypatch):
    t = FakeTerminal(trade_allowed=True)
    f, _ = mt5(monkeypatch, t)
    with pytest.raises(mt5_readonly.Mt5Error, match="read-only"):
        f.connect()
    assert t.closed


@pytest.mark.parametrize(
    "terminal,password", [(FakeTerminal(login=False), "x"), (FakeTerminal(symbol=False), "x"), (FakeTerminal(), None)]
)
def test_mt5_problems_are_explained(monkeypatch, terminal, password):
    f, _ = mt5(monkeypatch, terminal, password)
    with pytest.raises(mt5_readonly.Mt5Error):
        f.connect()


def test_mt5_learns_the_broker_time_zone(monkeypatch):
    t = FakeTerminal()
    f, state = mt5(monkeypatch, t)
    f.connect()
    assert str(state.inst.contract_size) == "10.0", "the broker's own contract size is used"
    two_hours = 7_200_000
    t.tick = SimpleNamespace(bid=3000.0, ask=3000.3, time_msc=START + two_hours)
    f.poll_tick(START)
    assert state.quote is None, "an old price could give the wrong shift"
    t.tick = SimpleNamespace(bid=3000.1, ask=3000.4, time_msc=START + two_hours + 1000)
    f.poll_tick(START + 1100)
    assert f.offset == two_hours and state.quote.ts == START + 1000
    for name in TIMEFRAMES:
        f.poll_bars(name, START)
    assert state.bars["15m"][-1].ts == START and not state.bars["15m"][-1].closed


def test_weekly_report():
    row = {"report_date_as_yyyy_mm_dd": "2026-12-21T00:00:00.000", "open_interest_all": "370718",
           "m_money_positions_long_all": "129294", "m_money_positions_short_all": "23643"}  # fmt: skip
    week = cftc.parse([row])[0]
    assert week.funds_net == 105_651 and week.known_ts > week.ts + 3 * 86_400_000
    weeks = [replace(week, ts=i, funds_long=week.funds_short + i) for i in range(60)]
    assert cftc.net_rank(weeks) == 1.0 and cftc.net_rank(weeks[:51]) is None


def test_history_check_finds_problems():
    bars = random_bars(6000)
    good = history.check(bars)
    assert good.usable and good.missing == 0 and good.fingerprint == history.check(bars).fingerprint
    holes = history.check(bars[:3000] + bars[3010:])
    assert holes.missing == 10 and not holes.usable
    assert history.check([*bars[:100], bars[50], *bars[100:]]).broken
    assert history.check([*bars[:-1], replace(bars[-1], high=0.0)]).broken == 1
    changed = [*bars[:-1], replace(bars[-1], volume=bars[-1].volume + 1)]
    assert history.check(changed).fingerprint != good.fingerprint
    assert not history.check([]).usable


def test_bigger_candles():
    bars = random_bars(400)
    hours = history.resample(bars, "1h")
    first = next(i for i, b in enumerate(bars) if b.ts % 3_600_000 == 0)
    part = bars[first : first + 4]
    assert hours[0].open == part[0].open and hours[0].close == part[3].close
    assert hours[0].high == max(b.high for b in part) and hours[0].volume == sum(b.volume for b in part)
    assert len(history.resample(bars[: first + 1] + bars[first + 2 :], "1h")) == len(hours) - 1


async def test_download_fills_only_what_is_missing():
    db = sqlite3.connect(":memory:")
    db.executescript(history.SCHEMA)
    now, listed = START + 700 * STEP + 5000, START
    calls = []

    def answer(request):
        q = request.url.params
        if "instruments" in request.url.path:
            return httpx.Response(200, json={"code": "0", "data": [{"listTime": str(listed)}]})
        end = int(q["after"])
        calls.append(end)
        times = [t for t in range(end - 300 * STEP, end, STEP) if listed <= t <= now]
        rows = [[str(t), "10", "12", "9", "11", "1", "2", "3", "1" if t + STEP <= now else "0"] for t in reversed(times)]
        return httpx.Response(200, json={"code": "0", "data": rows})

    async with httpx.AsyncClient(transport=httpx.MockTransport(answer)) as client:
        r = await history.download(OkxRest(client), db, "XAU-PERP", "X", now, lambda _: None)
        assert (r.bars, r.missing, r.broken) == (700, 0, 0) and len(calls) == 3
        await history.download(OkxRest(client), db, "XAU-PERP", "X", now, lambda _: None)
        assert len(calls) == 3
        db.execute("DELETE FROM history WHERE ts = ?", (START + 10 * STEP,))
        r = await history.download(OkxRest(client), db, "XAU-PERP", "X", now, lambda _: None)
        assert r.bars == 700 and len(calls) == 4


def test_recorder_writes_whole_files(tmp_path):
    state = MarketState(INSTRUMENTS["DEMO-GOLD"])
    demo = DemoFeed(state)
    demo.build_history(START)
    rec = Recorder(tmp_path)
    for i in range(40):
        demo.step(START + i * 250)
        rec.sample(state, START + i * 250)
    rec.flush(START)
    files = sorted(tmp_path.rglob("*.parquet"))
    assert len(files) == 2 and not list(tmp_path.rglob("*.tmp"))
    ids = pq.read_table(tmp_path / "DEMO-GOLD/trades" / f"{START}.parquet")["id"].to_pylist()
    assert ids == sorted(set(ids))
    assert rec.usage()["files"] == 2


def test_recorder_stops_when_the_disk_is_nearly_full(tmp_path, monkeypatch):
    rec = Recorder(tmp_path)
    rec.rows[("X", "book")] = [{"ts": 1}]
    monkeypatch.setattr("marketmind.data.recorder.shutil.disk_usage", lambda _: SimpleNamespace(free=1))
    rec.flush(1)
    assert "disk space" in rec.problem and not list(tmp_path.rglob("*.parquet"))


FREE = replace(INSTRUMENTS["XAUUSD"].costs, slippage=0, assumed_spread=0, holding_bps_per_8h=0, fee_bps=0)


def test_backtest_hand_worked_trade():
    bars = [Bar(START + i * STEP, 100, 101, 99, 100, 1) for i in range(5)]
    bars[3] = replace(bars[3], high=106.0)
    ctx = backtest.make_context(bars, "15m")
    sig = Signal(1, Side.LONG, 98.0, 2.0, "")
    r = backtest.simulate(ctx, [sig], FREE)
    assert [(t.entry_index, t.exit_index, t.r, t.reason) for t in r] == [(2, 3, 2.0, "TARGET")]
    assert backtest.simulate(ctx, [replace(sig, stop=100.5)], FREE) == [], "already past the stop"
    costly = replace(FREE, assumed_spread=1)
    assert backtest.simulate(ctx, [sig], costly) == [], "costs above a quarter of the risk are skipped, as in the live gate"


def test_backtest_does_not_see_the_future():
    ctx = backtest.make_context(random_bars(1500, 4), "15m")
    part = backtest.make_context(random_bars(1500, 4)[:1000], "15m")
    for fn in (backtest.channel_breakout, backtest.STRATEGIES["sweep_reversal"].signals,
               backtest.STRATEGIES["squeeze_breakout"].signals):  # fmt: skip
        full = [s for s in fn(ctx, Params()) if s.index < 1000]
        assert full == fn(part, Params())


def test_a_strategy_with_no_edge_is_not_proven():
    r = backtest.study(random_bars(9000, 5), "15m", "sweep_reversal", INSTRUMENTS["XAUUSD"].costs, [])
    assert r["verdict"] in ("NOT_PROVEN", "TOO_FEW_TRADES")
    assert r["trials"] == len(r["new_trials"]) == 24
    assert all(point[0] >= r["unseen_from"] for curve in r["curves"].values() for point in curve)


def test_more_tries_make_luck_look_better():
    rng = np.random.default_rng(1)
    r = (rng.normal(0.12, 1, 400)).tolist()
    few = stats.deflated_sharpe(r, [0.0, 0.05])
    many = stats.deflated_sharpe(r, list(rng.normal(0, 0.05, 500)))
    assert few > many
    assert stats.deflated_sharpe([1.0] * 5, []) is None and stats.sharpe([1.0] * 50) is None


def test_bootstrap_range_covers_the_truth():
    rng = np.random.default_rng(2)
    hits = 0
    for _ in range(100):
        low, high = stats.bootstrap_mean(rng.normal(0.1, 1, 200).tolist(), draws=400)
        hits += low <= 0.1 <= high
    assert hits >= 85


def test_forecast_needs_history_and_uses_only_the_past():
    assert forecast.forecast(random_bars(96 * 20)) is None
    bars = random_bars(96 * 200, 6)
    f = forecast.forecast(bars)
    assert f and 0 < f.typical_pct < f.wide_pct
    days, vol, _ = forecast.daily(bars)
    changed = vol.copy()
    changed[100:] = 9.0
    np.testing.assert_array_equal(forecast._features(vol, 100, days[100]), forecast._features(changed, 100, days[100]))


@given(st.lists(st.tuples(st.sampled_from(CATEGORIES), st.sampled_from(A), st.sampled_from(Direction)), max_size=30))
def test_missing_evidence_never_counts(rows):
    readings = [Reading(c[0], c[1], c[2], a, "", d) for c, a, d in rows]
    groups = combine(readings)
    assert groups == combine([r for r in readings if r.availability is A.VERIFIED])
    assert sum(len(v) for v in groups.values()) == 6
    for g in {c[1] for c in CATEGORIES}:
        if not any(r.group == g and r.availability is A.VERIFIED for r in readings):
            assert g in groups["missing"]


async def test_okx_feed_loads_everything_from_recorded_answers():
    now = START + 3 * STEP

    def answer(request):
        path, q = request.url.path, request.url.params
        if "candles" in path:
            step = {"1m": 60_000, "5m": 300_000, "15m": STEP, "1H": 3_600_000, "4H": 14_400_000, "1Dutc": 86_400_000}[
                q["bar"]
            ]
            end = int(q.get("after", now + 1))
            times = [t for t in range(end - end % step, end - end % step - 300 * step, -step) if t < end]
            data = [[str(t), "10", "12", "9", "11", "1", "2", "3", "1" if t + step <= now else "0"] for t in times]
        elif "open-interest-history" in path:
            data = [["2", "0", "20", "0"], ["1", "0", "10", "0"]]
        elif "open-interest" in path:
            data = [{"ts": "3", "oiCcy": "30"}]
        elif "funding" in path:
            data = [{"fundingRate": "0.0002", "fundingTime": "99"}]
        else:
            data = [{"details": [{"ts": "5", "bkPx": "10", "sz": "1", "posSide": "long", "side": "sell"}]}]
        return httpx.Response(200, json={"code": "0", "data": data})

    async with httpx.AsyncClient(transport=httpx.MockTransport(answer)) as client:
        state = MarketState(INSTRUMENTS["XAU-PERP"])
        f = OkxFeed(state, OkxRest(client))
        bars = await f.rest.bars("X", "15m", 900)
        assert len(bars) >= 900 and [b.ts for b in bars] == sorted({b.ts for b in bars})
        for _ in range(2):
            await f._load_open_interest()
            await f._load_liquidations()
        await f._load_funding()
        assert [v for _, v in state.open_interest] == [10, 20, 30]
        assert len(state.liquidations) == 1 and state.funding_rate == 0.0002


async def test_okx_refusal_is_an_error():
    transport = httpx.MockTransport(lambda _: httpx.Response(200, json={"code": "50011", "msg": "Too many", "data": []}))
    async with httpx.AsyncClient(transport=transport) as client:
        with pytest.raises(OkxError, match="Too many"):
            await OkxRest(client).get("/x")
