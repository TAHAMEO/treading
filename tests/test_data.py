"""Feeds: OKX messages, the MT5 stand-in, the weekly report, history checks, recorder, research and forecast."""

import asyncio
import sqlite3
from dataclasses import replace
from decimal import Decimal
from types import SimpleNamespace

import httpx
import numpy as np
import pyarrow.parquet as pq
import pytest
from hypothesis import given
from hypothesis import strategies as st

from marketmind.core.clock import now_ms
from marketmind.core.instruments import INSTRUMENTS
from marketmind.core.types import TIMEFRAMES, Availability, Bar, Direction, Quote, Reading
from marketmind.data import cftc, history, mt5_readonly, okx
from marketmind.data.demo import DemoFeed
from marketmind.data.okx import OkxError, OkxFeed, OkxRest, parse_liquidations
from marketmind.data.recorder import Recorder
from marketmind.engine.market import BUILT_FROM, MarketState
from marketmind.evidence.readings import CATEGORIES, combine
from marketmind.research import backtest, batch, forecast, stats
from marketmind.strategy import signals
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


async def test_a_line_that_goes_silent_is_noticed_and_given_up(monkeypatch):
    """A lost Wi-Fi signal closes nothing: the messages simply stop."""
    monkeypatch.setattr(okx, "QUIET_SECONDS", 0.05)
    state = MarketState(INSTRUMENTS["BTC-PERP"])
    state.quote, state.ok_ts["quote"] = Quote(Decimal(1), Decimal(2), now_ms()), now_ms()
    sent, at_goodbye = [], []

    class Line:
        answers = 2

        async def __aenter__(self):
            return self

        async def __aexit__(self, *_):
            at_goodbye.append(state.connected)

        async def send(self, text):
            sent.append(text)

        async def recv(self):
            if sent[-1] == "ping" and Line.answers:
                Line.answers -= 1
                sent.append("answered")
                return "pong"
            await asyncio.Event().wait()

    def dial(_url, **options):
        assert options["close_timeout"] <= 1
        return Line()

    monkeypatch.setattr(okx.websockets, "connect", dial)
    feed = okx.OkxFeed(state, None)

    async def nothing():
        pass

    monkeypatch.setattr(feed, "_fill_trades", nothing)
    with pytest.raises(TimeoutError):
        await asyncio.wait_for(feed._socket_once(), 5)
    assert sent[1:] == ["ping", "answered", "ping", "answered", "ping"], "a quiet market that answers is left alone"
    assert at_goodbye == [False], "prices must stop counting as live before the slow goodbye"


def test_a_lost_connection_shows_at_once():
    """Bug 18: for 15 seconds after the internet went away, old prices were still marked as live."""
    f, state = feed()
    f.handle(book("snapshot", -1, 5, [["3600.5", "5", "0", "1"]], [["3600.6", "5", "0", "1"]]))
    channels = ("quote", "book", "trades")
    state.ok_ts |= dict.fromkeys(("quote", "book"), START)
    assert [state.status(c, START + 100)[0] for c in channels] == [A.VERIFIED] * 3
    state.lost_connection("gone")
    for c in channels:
        status, text = state.status(c, START + 2100)
        assert status is A.STALE and "connection was lost" in text and "2 seconds" in text


async def test_missed_trades_restart_the_running_delta():
    def rows(ids):
        return [{"tradeId": str(i), "px": "3600", "sz": "1", "side": "buy", "ts": str(START + i)} for i in ids]

    pages = [rows(range(1, 11)), rows(range(8, 15)), rows(range(40, 50))]

    def answer(_):
        return httpx.Response(200, json={"code": "0", "data": pages.pop(0)})

    async with httpx.AsyncClient(transport=httpx.MockTransport(answer)) as client:
        state = MarketState(INSTRUMENTS["XAU-PERP"])
        f = OkxFeed(state, OkxRest(client))
        await f._fill_trades()
        await f._fill_trades()
        assert len(state.flow.trades) == 14, "overlap is joined without repeats"
        await f._fill_trades()
        assert len(state.flow.trades) == 10 and state.flow.started_ts == START + 40


async def test_trades_between_the_list_and_the_live_feed_are_not_lost():
    """Bug 17: the exchange's list ends a little before the live feed starts. The trades between were lost."""
    listed = [5, 5, 9]  # the last trade number in the list, at each look

    def row(i, **more):
        return {"tradeId": str(i), "px": "3600", "sz": "1000", "side": "buy", "ts": str(START + i), **more}

    def answer(_):
        end = listed.pop(0) if len(listed) > 1 else listed[0]
        return httpx.Response(200, json={"code": "0", "data": [row(i) for i in range(end, 0, -1)]})

    def live(i, count):
        f.handle({"arg": {"channel": "trades"}, "data": [row(i, sz=str(1000 * count), count=str(count))]})

    async with httpx.AsyncClient(transport=httpx.MockTransport(answer)) as client:
        state = MarketState(INSTRUMENTS["XAU-PERP"])
        f = OkxFeed(state, OkxRest(client))
        total = lambda: sum(m.buy for m in state.flow.minutes)  # noqa: E731
        await f._fill_trades()
        live(9, 2)  # stands for trades 8 and 9, so 6 and 7 are missing
        live(10, 1)
        assert total() == pytest.approx(5) and len(f.waiting) == 2, "nothing is added out of order"
        await f._fill_trades()
        assert total() == pytest.approx(5)
        await f._fill_trades()
        assert total() == pytest.approx(10) and state.flow.last_id == 10 and not f.waiting, "each trade counts once"
        live(10, 1)
        live(12, 2)
        assert total() == pytest.approx(12)
        # When the list never catches up, the count starts again instead of hiding the hole.
        live(20, 1)
        for _ in range(okx.FILL_TRIES):
            assert state.flow.last_id == 12
            await f._fill_trades()
        assert total() == pytest.approx(1) and state.flow.last_id == 20 and state.flow.started_ts == START + 20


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
    TIMEFRAME_M1, TIMEFRAME_M5, TIMEFRAME_M15, TIMEFRAME_M30 = 1, 5, 15, 30
    TIMEFRAME_H1, TIMEFRAME_H2, TIMEFRAME_H4, TIMEFRAME_D1 = 60, 120, 240, 1440

    def __init__(self, trade_allowed=False, symbol=True, login=True):
        self.trade_allowed, self.symbol, self.login = trade_allowed, symbol, login
        self.closed = False
        self.others, self.positions, self.deals = (), (), ()
        self.tick = None
        self.now = START

    def initialize(self, **_):
        return self.login

    def shutdown(self):
        self.closed = True

    def account_info(self):
        return SimpleNamespace(
            trade_allowed=self.trade_allowed, company="A Broker", currency="USD", balance=1000.0, equity=1010.0,
            margin_level=0.0, name="Somebody", login=1,
        )  # fmt: skip

    def symbol_select(self, *_):
        return self.symbol

    def symbol_info(self, _):
        return SimpleNamespace(
            trade_contract_size=10.0, volume_step=0.1, volume_min=0.1, volume_max=20.0, point=0.01, digits=2
        )

    def symbols_get(self, _):
        return self.others

    def positions_get(self):
        return self.positions

    def history_deals_get(self, *_):
        return self.deals

    def symbol_info_tick(self, _):
        return self.tick

    def copy_rates_from_pos(self, _, timeframe, start, count):
        step = timeframe * 60
        last = (self.now + 7_200_000) // 1000 // step * step
        return [{**ROW, "time": last - i * step} for i in reversed(range(count))]


def mt5(monkeypatch, terminal, password="secret"):  # pragma: allowlist secret
    monkeypatch.setattr(mt5_readonly.keyring, "get_password", lambda *_: password)
    state = MarketState(INSTRUMENTS["XAUUSD"])
    return mt5_readonly.Mt5Feed(state, 1, "Broker", "XAUUSD", terminal=terminal), state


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
    for name in (t for t in TIMEFRAMES if t not in BUILT_FROM):
        f.poll_bars(name, START)
    assert set(state.bars) == set(TIMEFRAMES)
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
    db = sqlite3.connect(":memory:", check_same_thread=False)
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
    r = backtest.study(backtest.Shared(random_bars(9000, 5), "15m"), "sweep_reversal", INSTRUMENTS["XAUUSD"].costs, 0)
    assert r["verdict"] in ("NOT_PROVEN", "TOO_FEW_TRADES")
    assert r["trials"] == len(r["new_trials"]) == 24
    assert all(point[0] >= r["unseen_from"] for curve in r["curves"].values() for point in curve)


def test_more_tries_make_luck_look_better():
    x = np.random.default_rng(1).normal(0, 1, 400)
    r = (0.12 + (x - x.mean()) / x.std(ddof=1)).tolist()  # a Sharpe of exactly 0.12
    chances = [stats.deflated_sharpe(r, tries) for tries in (1, 2, 24, 500)]
    assert chances == sorted(chances, reverse=True) and chances[0] > 0.98 and chances[-1] < 0.5
    assert stats.deflated_sharpe([1.0] * 5, 1) is None and stats.sharpe([1.0] * 50) is None


@pytest.mark.parametrize("tries", [24, 400])
def test_the_best_of_many_worthless_ideas_does_not_pass(tries):
    """The bar must sit where luck really ends up, and the luckiest of many worthless ideas must stay under it."""
    rng, trades = np.random.default_rng(3), 150
    x = rng.standard_t(6, (400, tries, trades))
    best = (x.mean(axis=2) / x.std(axis=2, ddof=1)).max(axis=1)
    assert stats.expected_best_sharpe(tries, trades) == pytest.approx(best.mean(), rel=0.04)
    row = np.arange(400), (x.mean(axis=2) / x.std(axis=2, ddof=1)).argmax(axis=1)
    fooled = np.mean([stats.deflated_sharpe(r.tolist(), tries) >= 0.95 for r in x[row]])
    assert fooled <= 0.02


def test_poor_ideas_beside_a_good_one_do_not_hide_it():
    """The bar used to rise with the spread between ideas, so a strong idea was marked down for beating weak ones."""
    r = np.random.default_rng(4).normal(0.4, 1.4, 180).tolist()
    assert stats.deflated_sharpe(r, 24) > 0.95


def test_bootstrap_range_covers_the_truth():
    rng = np.random.default_rng(2)
    hits = 0
    for _ in range(100):
        low, high = stats.bootstrap_mean(rng.normal(0.1, 1, 200).tolist(), draws=400)
        hits += low <= 0.1 <= high
    assert hits >= 85


def whole_days(days, seed):
    first = START - START % 86_400_000
    return [replace(b, ts=first + n * STEP) for n, b in enumerate(random_bars(96 * days, seed))]


def test_forecast_needs_enough_history():
    assert forecast.fit([]) is None and forecast.fit(whole_days(149, 6)) is None
    model = forecast.fit(whole_days(150, 6))
    f = model.update([])
    assert 0 < f.typical_pct < f.wide_pct and f.scored_days == 30 and f.so_far_pct == 0 == f.bars_seen


def test_daily_numbers_by_hand():
    one = [Bar(n * STEP, 100, 101, 100, 100.5, 1) for n in range(96)]
    one[40] = replace(one[40], high=103.0)
    days = forecast.daily([*one, *(replace(b, ts=b.ts + 96 * STEP) for b in one[:95])])
    assert days.start == [0], "a day with a missing candle is left out"
    variance = (95 * np.log(1.01) ** 2 + np.log(1.03) ** 2) / (4 * np.log(2))
    assert days.vol[0] == pytest.approx(0.5 * np.log(variance))
    assert np.exp(days.travelled[0, [0, 39, 40, 95]]) == pytest.approx([0.01, 0.01, 0.03, 0.03])
    assert np.exp(days.span[0]) == pytest.approx(0.03)


def test_past_guesses_never_use_later_days():
    """Changing everything after a day must leave every earlier guess as it was, before and during the day."""
    bars = whole_days(200, 6)
    cut = 96 * 180
    wild = [*bars[:cut], *(replace(b, high=b.high * 1.2, low=b.low * 0.8) for b in bars[cut:])]
    a, b = forecast.fit(bars), forecast.fit(wild)
    before = 180 - forecast.WARMUP
    np.testing.assert_array_equal(a.guess[: before + 1], b.guess[: before + 1])
    assert not np.allclose(a.guess[before + 1 :], b.guess[before + 1 :])
    # The same fit on fewer days gives exactly the guess that was scored for that day.
    assert forecast.fit(bars[:cut]).guess[-1] == a.guess[before]


@pytest.mark.parametrize("seen", [1, 40, 95, 96])
def test_forecast_learns_during_the_day(seen):
    bars = whole_days(260, 8)
    model, today = forecast.fit(bars[: 96 * 259]), bars[96 * 259 :]
    f = model.update(today[:seen])
    used = min(seen, 95)
    reach = max(b.high for b in today[:seen]) - min(b.low for b in today[:seen])
    assert f.bars_seen == used and f.so_far_pct == pytest.approx(reach / today[0].open * 100)
    assert f.so_far_pct <= f.typical_pct <= f.wide_pct, "the day cannot end smaller than it already is"
    if seen >= 40:
        assert f.error < model.update([]).error
    # A hole in today's candles could hide a high or a low: the first guess stands.
    if seen > 2:
        assert model.update([*today[: seen // 2], *today[seen // 2 + 1 : seen]]) == model.update([])
    assert model.update(bars[:50]) == model.update([]), "candles of other days are ignored"


def test_breakouts_match_a_plain_loop():
    """The fast versions must find exactly what a candle-by-candle reading of the rule finds."""
    for seed in range(4):
        ctx = backtest.make_context(random_bars(3000, seed), "1h")
        s, v, p = ctx.s, ctx.v, Params()
        bands, squeezed, channel = [], [], []
        for i in range(1, len(s)):
            atr = v.atr[i]
            if np.isnan(atr) or atr <= 0:
                continue
            now, before = v.percent_b[i], v.percent_b[i - 1]
            side = 1 if now > 1 and before <= 1 else -1 if now < 0 and before >= 0 else 0
            stop = s.close[i] - side * p.stop_atr * atr
            if side and i >= 6:
                bands.append((i, side, stop))
                quiet = v.bandwidth_rank[i - 5 : i]
                if not np.isnan(quiet).any() and quiet.min() <= signals.SQUEEZE_RANK:
                    squeezed.append((i, side, stop))
            top, bottom = v.donchian_upper[i - 1], v.donchian_lower[i - 1]
            side = 1 if s.close[i] > top else -1 if s.close[i] < bottom else 0
            if side:
                channel.append((i, side, s.close[i] - side * p.stop_atr * atr))
        for rule, expected in (
            (signals.band_breakout, bands), (signals.squeeze_breakout, squeezed), (signals.channel_breakout, channel),
        ):  # fmt: skip
            found = [(x.index, 1 if x.side is Side.LONG else -1, x.stop) for x in rule(ctx, p)]
            assert [f[:2] for f in found] == [x[:2] for x in expected] and len(found) > 5
            np.testing.assert_allclose([f[2] for f in found], [x[2] for x in expected])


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


def test_the_data_check_by_hand():
    """Every number and sentence an owner sees before trusting a download."""
    none = history.check([])
    assert none == history.DataCheck(0, 0, 0, 0, 0, 0, "", False, "No history has been downloaded.")

    def flat(n, first=1_700_000_100_000):
        return [Bar(first + i * STEP, 100.0, 101.0, 99.0, 100.0, 1.0) for i in range(n)]

    def told(bars):
        c = history.check(bars)
        return c.bars, c.missing, c.broken, c.jumps, c.usable, c.summary

    fine, short = "Passed: candles are in order, complete and possible.", "Too little history to test on."
    c = history.check(flat(5000))
    assert (c.first_ts, c.last_ts) == (1_700_000_100_000, 1_700_000_100_000 + 4999 * STEP) and len(c.fingerprint) == 16
    assert told(flat(5000)) == (5000, 0, 0, 0, True, fine)
    assert told(flat(4999)) == (4999, 0, 0, 0, False, short)
    # Up to one candle in a thousand may be missing: 5 of 5,000 still pass, 6 do not.
    b = flat(5010)
    assert told(b[:100] + b[105:5005]) == (5000, 5, 0, 0, True, fine)
    assert told(b[:100] + b[106:5006]) == (5000, 6, 0, 0, False, "Failed: 0 broken and 6 missing candles.")
    twice = flat(5000)
    assert told([*twice[:10], twice[9], *twice[10:]])[2:] == (1, 0, False, "Failed: 1 broken and 0 missing candles.")
    crooked = [*flat(4999), replace(twice[-1], ts=twice[-1].ts + 1, high=0.0)]
    assert told(crooked)[2:] == (2, 0, False, "Failed: 2 broken and 0 missing candles.")
    # A jump is an open more than 2% away from the last close. It is counted, not refused.
    for start, jumps in ((101.9, 0), (102.0, 0), (102.1, 1), (97.9, 1)):
        jumpy = [*flat(4999), replace(twice[-1], open=start, high=103.0, low=97.0)]
        assert told(jumpy) == (5000, 0, 0, jumps, True, fine)


def test_bigger_candles_by_hand():
    hour = TIMEFRAMES["1h"]
    rows = [(10, 12, 9, 11, 1), (11, 15, 10, 14, 2), (14, 14, 7, 8, 3), (8, 9, 8, 9, 4)]
    bars = [Bar(5 * hour + i * STEP, *map(float, r)) for i, r in enumerate(rows)]
    assert history.resample(bars, "1h") == [Bar(5 * hour, 10.0, 15.0, 7.0, 9.0, 10.0)]
    after = [replace(b, ts=b.ts + hour) for b in bars]
    assert [b.ts for b in history.resample([*bars, *after[:3]], "1h")] == [5 * hour], "an unfinished hour is left out"
    assert [b.ts for b in history.resample([*bars[1:], *after], "1h")] == [6 * hour]
    assert history.resample(bars, "15m") == bars


def test_a_group_of_tests_gives_what_each_gives_alone(tmp_path):
    path = tmp_path / "history.db"
    bars = [replace(b, ts=1_700_006_400_000 + i * STEP) for i, b in enumerate(random_bars(9000, 4, step=STEP))]
    db = sqlite3.connect(path)
    db.executescript(history.SCHEMA)
    history.store(db, "XAU-PERP", bars)
    db.commit()
    db.close()
    until = bars[-101].ts
    tests = [
        batch.Test("XAU-PERP", s, "1h", c, 9) for s in ("squeeze_breakout", "sweep_reversal") for c in ("XAU-PERP", "XAUUSD")
    ]
    together = batch.run_group(path, until, tests)
    shared = backtest.Shared(history.resample(bars[:-100], "1h"), "1h")
    assert together == [backtest.study(shared, t.strategy, INSTRUMENTS[t.cost_symbol].costs, 9) for t in tests]
    assert together[0] != together[1], "the costs asked for are the costs used"
