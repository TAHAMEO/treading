"""Version 3: the scorer, selling half early, all candle lengths, twenty indicators, and what a year could look like."""

import json
from dataclasses import replace
from decimal import Decimal as D
from itertools import pairwise
from pathlib import Path

import numpy as np
import pytest

from marketmind.api import views
from marketmind.core.instruments import INSTRUMENTS, gold_at_broker_costs, related
from marketmind.core.types import TIMEFRAMES, Bar, Setup, Side
from marketmind.engine import insight, plan
from marketmind.engine.analysis import analyse
from marketmind.engine.market import MarketState
from marketmind.features import indicators as ind
from marketmind.features.volatility import atr, ema, to_series
from marketmind.ledger.ledger import Kind, LedgerName
from marketmind.research import backtest
from marketmind.research import indicators as lab
from marketmind.strategy import score
from marketmind.strategy.signals import Params, any_breakout, breakouts
from tests.helpers import random_bars
from tests.test_engine import w  # noqa: F401
from tests.test_trend import GOLD, H4, MINUTE, context, flat_then, same_view

HOUR = TIMEFRAMES["1h"]


# --- the scorer -------------------------------------------------------------------------------------------
def test_the_shipped_scorer_gives_the_same_answers_as_the_one_that_was_tested():
    """The expected numbers come from scikit-learn, with the very model that took the exam."""
    rows = np.array(
        [
            [0.1, 0.5, 5.0, 1.5, 0.9, 0.03, 3.0, 55, 240, 5],
            [0.95, 0.1, 14.0, 0.2, 0.4, 0.15, 0.5, 55, 60, 1],
            [np.nan, 2.5, 7.0, 2.8, 0.99, 0.02, 5.0, 55, 180, 4],
        ]
    )
    assert score.chance(rows) == pytest.approx(EXPECTED, abs=1e-7)
    assert score.model()["threshold"] == 0.62 and score.chance(np.array([[1e9] * 10]))[0] <= 1


EXPECTED = [0.67560938, 0.38173424, 0.69207218]


def test_reasons_name_the_strongest_parts_first_and_say_which_way_they_pull():
    good = score.reasons([0.1, 0.5, 5.0, 1.5, 0.9, 0.03, 3.0, 55, 240, 5])
    assert [r["helps"] for r in good] == [True] * 3 and good[0]["text"] == "The market was calm before it"
    bad = score.reasons([0.95, 0.1, 14.0, 0.2, 0.4, 0.15, 0.1, 55, 60, 1], count=4)
    assert [r["helps"] for r in bad] == [False] * 4
    assert "Little push in the last candles" in [r["text"] for r in bad]
    everything = score.reasons([0.1] * 10, count=10)
    assert len(everything) == 7, "three numbers mean little to a reader and are left out"


def test_votes_use_only_what_had_closed():
    bars = random_bars(300, 4, step=HOUR)
    s = to_series(bars)
    sides = np.sign(s.close - ema(s.close, 50))
    ends = np.array([s.ts[100] + HOUR - 1, s.ts[100] + HOUR, s.ts[100] + HOUR + 1, s.ts[-1] + 9 * HOUR])
    got = score.votes(ends, {"1h": s})
    assert got["1h"].tolist() == [sides[99], sides[100], sides[100], sides[-1]]
    assert all(np.isnan(got[f]).all() for f in score.FRAMES if f != "1h")
    young = score.votes(np.array([0, s.ts[48] + HOUR, s.ts[49] + HOUR]), {"1h": s})["1h"]
    assert np.isnan(young[:2]).all() and young[2] == sides[49], "unknown until 50 candles have closed"
    assert np.isnan(score.votes(ends, {"1h": to_series(bars[:49])})["1h"]).all()


def test_calm_rank_by_hand():
    rng = np.random.default_rng(3)
    size, price = rng.uniform(1, 5, 700), rng.uniform(90, 110, 700)
    got = score.calm_rank(size, price)
    assert np.isnan(got[:249]).all() and np.isnan(score.calm_rank(size[:249], price[:249])).all()
    for i in (249, 400, 699):
        x = size[i - 249 : i + 1] / price[i - 249 : i + 1]
        assert got[i] == pytest.approx(sum(x < x[-1]) / 250)


def test_the_ten_numbers_of_a_breakout_by_hand():
    ctx = context(flat_then(*([100.0] * 200), 101.4), costs=INSTRUMENTS["XAUUSD"].costs)
    [b] = [b for b in breakouts(ctx) if b.index == len(ctx.s) - 1]
    a = float(ctx.v.atr[-1])
    top, low = 100.5, 99.5
    want = {
        "break_size": (101.4 - top) / a, "range_atr": (top - low) / a, "body": 1.4 / a,
        "close_pos": (101.4 - 99.5) / (101.9 - 99.5), "cost": (2 * 0.05 + 0.35) / (3 * a), "run": 1.4 / a,
        "N": 55, "tf": 240, "agree": 5,
    }  # fmt: skip
    got = dict(zip(score.model()["names"], b.numbers, strict=True))
    assert {k: got[k] for k in want} == pytest.approx(want) and got["vol_rank"] == score.calm_rank(ctx.v.atr, ctx.s.close)[-1]
    assert b.known and b.score == pytest.approx(score.chance(np.array([b.numbers]))[0])
    down = context([replace(x, open=200 - x.open, high=200 - x.low, low=200 - x.high, close=200 - x.close)
                    for x in flat_then(*([100.0] * 200), 101.4)], costs=INSTRUMENTS["XAUUSD"].costs)  # fmt: skip
    mirror = breakouts(down)[-1]
    assert mirror.index == len(down.s) - 1
    assert mirror.side is Side.SHORT
    for name, x, y in zip(score.model()["names"], b.numbers, mirror.numbers, strict=True):
        if name not in ("vol_rank", "cost"):
            assert x == pytest.approx(y), name


# --- selling half early -----------------------------------------------------------------------------------
def test_the_simulator_sells_half_and_moves_the_stop_as_worked_out_by_hand():
    free = replace(GOLD.costs, fee_bps=D(0), assumed_spread=D(0), slippage=D(0), holding_bps_per_8h=D(0))
    ctx = backtest.make_context(flat_then(101.4, 103.0, 107.0, 100.0), "4h")
    [sig] = [s for s in any_breakout(ctx, Params()) if s.index == 130]
    [t] = backtest.simulate(ctx, [sig], free)
    risk = 101.4 - sig.stop
    # Entry 101.4. The half goes in the candle that first trades half a risk higher; the rest ends at entry or better.
    first = next(i for i in range(131, 134) if ctx.s.high[i] >= 101.4 + risk / 2)
    assert (t.entry, t.half_index, t.reason) == (pytest.approx(101.4), first, "STOP") and t.exit >= 101.4 - 1e-9
    assert t.r == pytest.approx(0.25 + 0.5 * (t.exit - 101.4) / risk)
    never = backtest.simulate(ctx, [replace(sig, half=50.0)], free)[0]
    assert never.half_index is None and never.r == pytest.approx((never.exit - 101.4) / risk)


def smart(world, side=Side.LONG, money="100000", distance=30.0):
    way = 1 if side is Side.LONG else -1
    state = world.e.states["DEMO-GOLD"]
    open_ts = world.now - world.now % H4
    state.bars["4h"] = [Bar(open_ts - (200 - i) * H4, 3000, 3005, 2995, 3000, 1.0) for i in range(200)]
    world.price("DEMO-GOLD", 3000)
    world.do("ADD_ENTRY", ledger="PRACTICE", kind="DEPOSIT", amount=money)
    world.e.setups["s"] = Setup(
        "s", "DEMO-GOLD", "4h", "smart_breakout", side, open_ts, open_ts + H4, 3000.0, 3000.0 - distance * way, None, "x",
        3.0, 0.5, 0.65,
    )  # fmt: skip
    got = world.do("TAKE_SETUP", setup_id="s")
    assert got["ok"], got
    return way, world.e.broker.open_trades()[0]


@pytest.mark.parametrize("side", [Side.LONG, Side.SHORT])
def test_a_live_trade_sells_half_moves_its_stop_and_keeps_honest_books(w, side):  # noqa: F811
    way, t = smart(w, side)
    before = t.units
    assert t.half == t.entry + (t.entry - t.stop) / 2 and t.score == 0.65 and t.open_risk == t.risk > 0
    w.price("DEMO-GOLD", float(t.half) - 0.2 * way)
    w.e._watch_trades(w.now)
    assert w.e.broker.open_trades()[0].half_ts == 0, "not there yet"
    w.price("DEMO-GOLD", float(t.half) + 0.2 * way)
    for _ in range(3):
        w.e._watch_trades(w.now)
    [now] = w.e.broker.open_trades()
    assert (now.units * 2, now.stop, now.half_ts, now.open_risk, now.risk) == (before, t.entry, w.now, 0, t.risk)
    account = w.e.account(LedgerName.PRACTICE, w.now)
    assert account["open_risk"] == 0 and account["balance"] == 100_000 + now.banked_gross - now.banked_costs
    assert now.banked_gross == (abs(t.half - t.entry) * now.units).quantize(D("0.01"))
    [note] = [n["text"] for n in w.e.notices if "half was sold" in n["text"]]
    assert "the stop moved to the entry" in note
    shown = views.paper(w.e, LedgerName.PRACTICE)["open"][0]
    assert shown["half_ts"] == w.now and shown["banked_gross"] == str(now.banked_gross)
    w.price("DEMO-GOLD", float(t.entry) - 1 * way)
    w.e._watch_trades(w.now)
    row = w.e.db.execute("SELECT * FROM trades").fetchone()
    assert (row["status"], row["exit_reason"]) == ("CLOSED", "STOP")
    net = D(row["gross"]) - D(row["costs"])
    assert w.e.notices[-1]["text"].endswith(f"Result {net:+.2f} USD."), "the message counts both halves"
    assert w.e.ledger.balance(LedgerName.PRACTICE) == 100_000 + net and w.e.ledger.verify(LedgerName.PRACTICE)
    kinds = [x.kind for x in w.e.ledger.entries(LedgerName.PRACTICE)]
    assert kinds.count(Kind.TRADE_PNL) == 2
    [closed] = views.paper(w.e, LedgerName.PRACTICE)["closed"]
    assert closed["r"] == pytest.approx(float(net / t.risk)) and closed["net"] == str(net), "R is judged on the whole risk"
    assert 0 < closed["r"] < 0.3


@pytest.mark.parametrize("side", [Side.LONG, Side.SHORT])
def test_a_setup_names_the_price_at_which_half_is_closed(w, side):  # noqa: F811
    _, t = smart(w, side)
    s = w.e.setups["s"]
    w.e.setups["plain"] = replace(s, id="plain", strategy="trend_follow", half=0.0)
    shown = {x["id"]: x for x in views.setups(w.e)["setups"]}
    entry = float(shown["s"]["live_entry"])
    assert shown["s"]["half_price"] == pytest.approx(entry + (entry - s.stop) / 2) == pytest.approx(float(t.half))
    assert shown["plain"]["half_price"] is None


def test_the_smallest_size_is_not_split_but_its_stop_still_moves(w):  # noqa: F811
    _, t = smart(w, money="7000")
    assert t.volume == D("0.01")
    w.price("DEMO-GOLD", float(t.half) + 1)
    w.e._watch_trades(w.now)
    [now] = w.e.broker.open_trades()
    assert (now.units, now.stop, now.banked_gross, now.open_risk) == (t.units, t.entry, 0, 0)
    assert any("too small to split" in n["text"] for n in w.e.notices)
    assert [x.kind for x in w.e.ledger.entries(LedgerName.PRACTICE)] == [Kind.DEPOSIT], "nothing was sold, nothing is booked"


def test_half_can_be_sold_only_once(w):  # noqa: F811
    _, t = smart(w)
    inst = w.e.states["DEMO-GOLD"].inst
    w.e._half(t, t.half, w.now, inst)
    with pytest.raises(ValueError, match="already sold"):
        w.e._half(t, t.half, w.now, inst)
    assert not w.e.db.in_transaction and len(w.e.ledger.entries(LedgerName.PRACTICE)) == 3


def test_selling_half_of_bitcoin_with_fees_is_worked_out_by_hand(w):  # noqa: F811
    btc, opened = INSTRUMENTS["BTC-PERP"], w.now
    step = btc.volume_step * btc.contract_size
    assert (step, btc.costs.fee_bps, btc.costs.holding_bps_per_8h) == (D("0.0001"), 5, 1)
    already_open(w, "BTC-PERP")
    w.e.db.execute(
        "UPDATE trades SET units='0.0527', entry='90000.05', stop='87000', risk='160.13', opened_ts=?, trail=3, half='91500'",
        (opened,),
    )
    [t] = w.e.broker.open_trades()
    done = w.e.broker.take_half(t, D("91500.55"), opened + 12 * HOUR, btc)
    # Half of 0.0527 is 0.02635, rounded down to whole steps: 0.0263 sold, 0.0264 kept.
    # 0.0263 x 1500.50 = 39.46. Fees 0.05% of 2367.00 and of 2406.46, holding 0.01% x 1.5 of 2367.00: 2.7418 rounded up.
    assert (done.units, done.banked_gross, done.banked_costs) == (D("0.0264"), D("39.46"), D("2.75"))
    assert (done.stop, done.half_ts, done.checked_ts, done.open_risk) == (t.entry, w.now + 12 * HOUR, w.now + 12 * HOUR, 0)
    assert w.e.broker.open_trades() == [done], "what was saved is what was worked out"
    booked = [(x.kind, x.amount) for x in w.e.ledger.entries(LedgerName.PAPER)]
    assert sorted(booked, key=str) == sorted([(Kind.TRADE_PNL, D("39.46")), (Kind.FEE, D("-2.75"))], key=str)


@pytest.mark.parametrize(("path", "ends"), [("up", "OPEN"), ("up, back", "STOP"), ("down", "STOP")])
def test_a_pause_is_replayed_with_the_half_in_its_right_place(w, path, ends):  # noqa: F811
    _, t = smart(w)
    state = w.e.states["DEMO-GOLD"]
    first = w.now // MINUTE * MINUTE
    w.advance(20 * MINUTE)
    high, back = float(t.half) + 2, float(t.entry) - 3
    prices = {
        "up": {5: (3005, high)},
        "up, back": {5: (3005, high), 9: (back, 3005)},
        "down": {5: (2960, 3000), 9: (3005, high)},
    }
    bars = [Bar(m, 3005, 3006, 3004, 3005, 1.0) for m in range(first, w.now - w.now % MINUTE, MINUTE)]
    for k, (low, top) in prices[path].items():
        bars[k] = replace(bars[k], low=min(low, 3004), high=max(top, 3006))
    state.bars["1m"] = bars
    w.price("DEMO-GOLD", 3005)
    w.e._watch_trades(w.now)
    row = w.e.db.execute("SELECT * FROM trades").fetchone()
    halved = first + 6 * MINUTE if path != "down" else 0
    assert (row["half_ts"], row["exit_reason"] or row["status"]) == (halved, ends)
    if path == "up, back":
        assert row["closed_ts"] == first + 10 * MINUTE and D(row["exit"]) <= t.entry
    if path == "down":
        assert row["closed_ts"] == first + 6 * MINUTE


def already_open(world, symbol):
    names = "ledger,symbol,strategy,timeframe,side,volume,units,entry,stop,target,risk,opened_ts,checked_ts,expires_ts"
    names += ",status,reason,evidence"
    row = ("PAPER", symbol, "own", "1h", "long", "1", "1", "9", "8", "", "5", 1, 1, 9, "OPEN", "r", "{}")
    world.e.db.execute(f"INSERT INTO trades({names}) VALUES ({','.join('?' * len(row))})", row)


# --- limits ---------------------------------------------------------------------------------------------------
def test_two_markets_that_move_together_count_as_one_trade(w):  # noqa: F811
    gold, spot, btc, eth, demo = (INSTRUMENTS[k] for k in ("XAU-PERP", "XAUUSD", "BTC-PERP", "ETH-PERP", "DEMO-GOLD"))
    assert related(btc, eth) and related(gold, spot) and not related(gold, btc) and not related(demo, gold)
    setup = Setup("e", "ETH-PERP", "4h", "smart_breakout", Side.LONG, w.now, w.now + H4, 3000.0, 2900.0, None, "x", 3.0)
    paper = LedgerName.PAPER
    assert w.e._related(setup, paper) == ("", 0)
    already_open(w, "BTC-PERP")
    risk = w.e.broker.open_trades(paper)[0].open_risk
    assert risk > 0 and w.e._related(setup, paper) == (btc.name, risk)
    assert w.e._related(replace(setup, side=Side.SHORT), paper) == ("", risk)
    assert w.e._related(replace(setup, symbol="BTC-PERP"), paper) == ("", risk)
    assert w.e._related(replace(setup, symbol="XAU-PERP"), paper) == ("", 0)
    assert w.e._related(setup, LedgerName.CHALLENGE) == ("", 0)


def test_the_fall_from_the_best_counts_trading_only_and_can_start_again(w):  # noqa: F811
    book, name = w.e.ledger, LedgerName.PRACTICE
    book.post(name, Kind.DEPOSIT, D(10_000), w.now)
    for i, amount in enumerate((500, -300, -200, 100)):
        book.post(name, Kind.TRADE_PNL, D(amount), w.now + i + 1)
    book.post(name, Kind.WITHDRAWAL, D(-4000), w.now + 9)
    assert book.fall_since(name, 0) == 400
    assert w.e.account(name, w.now)["peak"] == 10_000 + 100 - 4000 + 400
    assert w.do("UPDATE_SETTINGS", changes={"drawdown_from_ts": w.now + 4})["ok"]
    account = w.e.account(name, w.now)
    assert account["peak"] == account["equity"] == 6_100, "after the owner looked at it, counting starts again"


def test_gold_can_be_judged_at_a_brokers_costs_but_not_halfway_through_a_trade(w):  # noqa: F811
    broker, spot = gold_at_broker_costs().costs, INSTRUMENTS["XAUUSD"].costs
    assert broker.fee_bps == 0 and broker.assumed_spread + 2 * broker.slippage == spot.assumed_spread + 2 * spot.slippage
    assert w.do("UPDATE_SETTINGS", changes={"gold_costs": "broker"})["ok"]
    assert w.e.states["XAU-PERP"].inst.costs == broker
    already_open(w, "XAU-PERP")
    assert "Close your open gold trade" in w.do("UPDATE_SETTINGS", changes={"gold_costs": "okx"})["error"]
    assert w.e.settings.gold_costs == "broker" and w.e.states["XAU-PERP"].inst.costs == broker


# --- all candle lengths -----------------------------------------------------------------------------------
@pytest.mark.parametrize(("small", "big", "parts"), [("5m", "10m", 2), ("1h", "3h", 3)])
def test_candles_that_no_feed_offers_are_built_from_smaller_ones(small, big, parts):
    step = TIMEFRAMES[small]
    start = 1_760_000_400_000 // (TIMEFRAMES["1d"]) * TIMEFRAMES["1d"]
    bars = [replace(b, ts=start + i * step) for i, b in enumerate(random_bars(parts * 40 + 1, 8))]
    bars[-1] = replace(bars[-1], closed=False)
    state = MarketState(GOLD)
    state.merge_bars(small, bars[1:20], 1)
    state.merge_bars(small, bars, 2)
    got = state.bars[big]
    assert len(got) == 41 and [b.closed for b in got] == [True] * 40 + [False] and got[0].ts == start
    for i, b in enumerate(got[:-1]):
        part = bars[i * parts : (i + 1) * parts]
        assert (b.open, b.close, b.volume) == (part[0].open, part[-1].close, sum(x.volume for x in part))
        assert (b.high, b.low) == (max(x.high for x in part), min(x.low for x in part))
    hole = [b for b in bars if b.ts != start + parts * 5 * step]
    broken, resting = MarketState(GOLD), MarketState(INSTRUMENTS["XAUUSD"])
    broken.merge_bars(small, hole, 1)
    resting.merge_bars(small, hole, 1)
    assert len(broken.bars[big]) == 40, "a candle with a missing part is never shown"
    assert len(resting.bars[big]) == 41, "but a broker's gold rests every night, so there it is normal"


def test_a_setup_waits_for_the_other_candle_lengths_but_not_for_ever(w):  # noqa: F811
    state = w.e.states["DEMO-GOLD"]
    end = w.now - w.now % HOUR
    assert state.frame_ready("30m", end)
    kept = state.bars["30m"]
    state.bars["30m"] = [b for b in kept if b.ts < end - TIMEFRAMES["30m"]]
    assert not state.frame_ready("30m", end)
    looked = []
    w.e.analysis = lambda *k: looked.append(k)
    w.e._seen_bar.clear()
    w.e._find_setups(state, end + 5000)
    assert ("DEMO-GOLD", "1h") not in looked
    w.e._find_setups(state, end + 91_000)
    assert ("DEMO-GOLD", "1h") in looked


def test_every_candle_length_is_in_the_table(w):  # noqa: F811
    got = views.frames(w.e, "DEMO-GOLD")
    assert [f["timeframe"] for f in got["frames"]] == ["5m", "10m", "15m", "30m", "1h", "2h", "3h", "4h", "1d"]
    trends = [f["trend"] for f in got["frames"]]
    assert got["agreement"] == {"up": trends.count(1), "down": trends.count(-1), "all": 9} and set(trends) <= {1, -1, 0}
    for f in got["frames"]:
        a = w.e.analysis("DEMO-GOLD", f["timeframe"])
        s = a.context.s
        assert f["buys"] + f["sells"] <= 40 and f["low"] <= s.close[-1] <= f["high"] and 0 <= f["place"] <= 1
        assert (
            f["trend"] == np.sign(s.close[-1] - ema(s.close, 50)[-1])
            and f["closed_ts"] == s.ts[-1] + TIMEFRAMES[f["timeframe"]]
        )
        assert f["move"] == pytest.approx((s.close[-1] - s.close[-6]) / a.context.v.atr[-1])
    empty = views.frames(w.e, "ETH-PERP")
    assert empty["agreement"]["all"] == 0 and not any(f["ready"] for f in empty["frames"])


# --- forty indicators -------------------------------------------------------------------------------------
def walk(n=900, seed=5):
    return to_series(random_bars(n, seed, step=HOUR))


OUTSIDE = {
    "ema_cross": ((4, 4), [[3137.7948, 3104.1128, 3215.0652, 3126.5639], [3141.8424, 3106.2356, 3208.565, 3123.0561]]),
    "golden_cross": ((1, 1), [[3146.906, 3107.506, 3207.918, 3122.9492], [3111.9255, 3114.744, 3159.8475, 3107.7351]]),
    "price_ema200": ((14, 14), [[3115.9557, 3112.7292, 3171.9137, 3107.713]]),
    "macd": ((24, 24), [[-7.1393, 0.6992, 0.3958, 1.6762], [-4.1094, -0.9383, 2.3766, 1.6867]]),
    "adx": ((6, 5), [[28.2618, 19.3274, 37.2529, 25.9921], [9.4658, 29.7208, 21.9527, 29.8948],
            [38.7707, 19.8396, 33.9041, 23.1794]]),
    "supertrend": ((12, 13), [[3138.0503, 3099.687, 3216.6235, 3126.3265]]),
    "parabolic": ((23, 23), [[3141.1193, 3096.5059, 3216.5634, 3127.1744]]),
    "ichimoku": ((11, 8), [[3149.85, 3106.675, 3201.625, 3120.4772], [3135.7, 3113.2, 3197.9, 3115.9552]]),
    "aroon": ((14, 14), [[5.0, 4.0, 13.0, 14.385], [25.0, 8.0, 0.0, 10.0367]]),
    "momentum": ((38, 40), [[-0.7304, 0.371, -0.3291, 0.0885]]),
    "rsi14": ((9, 18), [[36.5432, 60.9518, 39.9541, 54.9958]]),
    "rsi2": ((32, 44), [[63.3713, 80.275, 0.6021, 54.8993]]),
    "stochastic": ((14, 36), [[16.1339, 94.1606, 0.0, 57.6691], [11.1664, 92.7603, 0.0, 57.7524]]),
    "band_return": ((17, 19), [[3166.1659, 3110.1641, 3227.4974, 3138.3274], [3117.7441, 3093.1359, 3209.5526, 3114.8446]]),
    "cci": ((30, 25), [[-135.0454, 176.772, -147.6502, 26.7536]]),
    "band_break": ((19, 17), [[3166.1659, 3110.1641, 3227.4974, 3138.3274], [3117.7441, 3093.1359, 3209.5526, 3114.8446]]),
    "keltner": ((22, 11), [[3149.0128, 3111.2959, 3219.1734, 3134.3989], [3126.5768, 3096.9298, 3210.9571, 3118.7289]]),
    "channel20": ((36, 19), [[3154.8, 3113.5, 3224.6, 3137.691], [3114.7, 3095.6, 3210.7, 3114.7078]]),
    "channel55": ((22, 14), [[3158.3, 3133.2, 3224.6, 3142.3887], [3114.7, 3093.2, 3189.5, 3100.9383]]),
    "engulfing": ((72, 62), []),
    "hull": ((13, 14), [[3139.8135, 3100.0036, 3224.2568, 3128.5645]]),
    "kama": ((36, 37), [[3129.6716, 3105.0834, 3214.4578, 3127.2956]]),
    "vortex": ((34, 35), [[0.6123, 1.2434, 0.5762, 1.0723], [1.2924, 0.7328, 1.4572, 0.9322]]),
    "qqe": ((20, 20), [[29.2917, 56.7995, 44.1036, 55.041], [31.7312, 49.1323, 51.0212, 54.6264]]),
    "fisher": ((56, 56), [[-3.1391, 2.5105, -4.4305, 0.5016], [-2.7874, 2.1849, -4.0225, 0.5093]]),
    "squeeze": ((5, 9), [[-17.6226, 2.835, -10.0591, 2.327]]),
}  # fmt: skip
"""Buy and sell signals after candle 300, and every line at candles 500, 700 and 899
and on average over all candles from 300 on, worked out by TA-Lib and pandas-ta.

One change by hand: TA-Lib also sees two stochastic buys where both lines are equal, through noise in the 14th digit."""


@pytest.mark.parametrize("name", OUTSIDE)
def test_an_indicator_gives_the_same_numbers_as_other_peoples_programs(name):
    s, (counts, values) = walk(), OUTSIDE[name]
    lines = list(ind.INDICATORS[name].lines(s).values())
    assert len(lines) == len(values)
    for line, expected in zip(lines, values, strict=True):
        assert [*line[[500, 700, 899]], line[300:].mean()] == pytest.approx(expected, abs=6e-5)
    found = np.nan_to_num(ind.INDICATORS[name].fn(s))[300:]
    assert ((found > 0).sum(), (found < 0).sum()) == counts


@pytest.mark.parametrize("name", list(ind.INDICATORS))
def test_an_indicator_never_looks_ahead_and_speaks_both_ways(name):
    s = walk()
    fn = ind.INDICATORS[name].fn
    whole = np.nan_to_num(fn(s))
    assert len(whole) == len(s) and set(np.unique(whole)) <= {-1.0, 0.0, 1.0}
    if name != "golden_cross":
        assert (whole > 0).sum() > 3 and (whole < 0).sum() > 3
    for cut in (300, 555, 899):
        part = type(s)(*(getattr(s, f)[:cut] for f in ("ts", "open", "high", "low", "close", "volume")))
        assert np.array_equal(np.nan_to_num(fn(part)), whole[:cut]), "the past must not change when new candles arrive"
    for few in (1, 2, 5, 15, 30, 60):
        part = type(s)(*(getattr(s, f)[:few] for f in ("ts", "open", "high", "low", "close", "volume")))
        assert len(fn(part)) == few


def mirrored(s):
    return replace(s, open=9000 - s.open, high=9000 - s.low, low=9000 - s.high, close=9000 - s.close)


@pytest.mark.parametrize("name", list(ind.INDICATORS))
def test_an_indicator_treats_up_and_down_alike(name):
    s = walk(700, 9)
    a, b = (np.nan_to_num(ind.INDICATORS[name].fn(x)) for x in (s, mirrored(s)))
    # A tie, or a start that must pick a side, may differ. Nothing else may.
    start = {"parabolic": 40, "supertrend": 60, "half_trend": 30, "ut_bot": 30}.get(name, 0)
    if name == "chandelier":
        return  # Its published rule prefers the upper side when price is beyond both stops. See test_newer.py.
    assert (a[start:] != -b[start:]).mean() < 0.01


def test_indicators_against_the_plain_textbook_way():
    s = walk(400, 12)
    c = s.close
    gains, losses = np.maximum(np.diff(c), 0), np.maximum(-np.diff(c), 0)
    up, down = gains[:14].mean(), losses[:14].mean()
    plain = {14: 100 - 100 / (1 + up / down)}
    for i in range(14, len(gains)):
        up, down = (up * 13 + gains[i]) / 14, (down * 13 + losses[i]) / 14
        plain[i + 1] = 100 - 100 / (1 + up / down)
    got = ind.rsi(c, 14)
    assert np.isnan(got[:14]).all() and got[14:] == pytest.approx([plain[i] for i in range(14, 400)])
    signal = ind.INDICATORS["rsi14"].fn(s)
    want = [1 if plain[i - 1] < 30 <= plain[i] else -1 if plain[i - 1] > 70 >= plain[i] else 0 for i in range(15, 400)]
    assert signal[15:].tolist() == want
    got = ind.INDICATORS["channel20"].fn(s)
    state = [0] * 20 + [int(c[i] > max(s.high[i - 20 : i])) - int(c[i] < min(s.low[i - 20 : i])) for i in range(20, 400)]
    assert got[21:].tolist() == [state[i] if state[i] != state[i - 1] else 0 for i in range(21, 400)]
    got = ind.INDICATORS["momentum"].fn(s)
    sign = [np.sign(c[i] - c[i - 12]) for i in range(12, 400)]
    assert got[13:].tolist() == [int(b > 0 >= a) - int(b < 0 <= a) for a, b in pairwise(sign)]


def test_supertrend_and_parabolic_stay_on_the_right_side_of_price():
    s = walk(1500, 3)
    size = atr(s, 10)
    way, line = ind.supertrend(s)
    turns = np.flatnonzero((way[1:] != way[:-1]) & (way[:-1] != 0)) + 1
    assert len(turns) > 10 and not way[: np.flatnonzero(size > 0)[0]].any()
    for i in turns:
        assert (s.close[i] - s.close[i - 1]) * way[i] > 0, "it turns with price"
    known = way != 0
    assert ((s.close - line)[known] * way[known] >= 0).all(), "the line is drawn on the side it stands for"
    dots, spots = ind.parabolic(s)
    turns = np.flatnonzero(dots[1:] != dots[:-1]) + 1
    gap = np.where(dots > 0, s.low, -s.high) - spots * dots
    assert (gap[1:] >= -1e-9).all()
    assert len(turns) > 50
    for a, b in pairwise(turns):
        assert b - a >= 1 and dots[a] == -dots[b]


def test_years_of_candles_worked_through_in_parts_have_no_seam():
    s = walk(45_000, 9)
    for whole, first in ((ind.cci_line(s), 19), (score.calm_rank(atr(s), s.close), score.CALM_BARS - 1)):
        assert np.isnan(whole[:first]).all()
        for end in (20_000, 20_019, 20_020, 20_250, 40_100, 40_260, 45_000):
            part = type(s)(*(getattr(s, f)[end - 600 : end] for f in ("ts", "open", "high", "low", "close", "volume")))
            if first == 19:
                assert whole[end - 1] == pytest.approx(ind.cci_line(part)[-1])
            else:
                x = (atr(s) / s.close)[end - score.CALM_BARS : end]
                assert whole[end - 1] == pytest.approx((x < x[-1]).mean())


STRIPS = {"macd", "adx", "aroon", "momentum", "rsi14", "rsi2", "stochastic", "cci"}
STRIPS |= {"vortex", "wave_trend", "qqe", "connors", "fisher", "squeeze", "look_alike"}


@pytest.mark.parametrize("name", ind.INDICATORS)
def test_the_drawn_lines_explain_the_signals_and_never_look_ahead(name):
    s = walk(700, 21)
    i = ind.INDICATORS[name]
    lines, found = i.lines(s), np.nan_to_num(i.fn(s))
    for k, v in i.lines(s.cut(500)).items():
        assert len(lines[k]) == 700 and np.isfinite(lines[k][300:]).all()
        np.testing.assert_array_equal(v, lines[k][:500], k)
    if name == "engulfing":
        assert not lines
        return
    if name == "narrow_break":
        assert not lines
        return
    assert (i.levels is not None) == (name in STRIPS)
    x = list(lines.values())
    was = np.roll(x[0], 1)
    if name in ("hull", "half_trend", "range_filter"):
        before = np.roll(x[0], 2 if name == "hull" else 1)
        above, below = (x[0] > before), (x[0] < before)
        if name == "half_trend":
            above, below = s.close > x[0], s.close < x[0]
    elif name in ("ema_cross", "golden_cross", "macd", "aroon", "vortex", "qqe", "fisher", "wave_trend"):
        above, below = x[0] > x[1], x[0] < x[1]
    elif name == "adx":
        above, below = x[1] > x[2], x[1] < x[2]
    elif name == "chandelier":
        return  # Price may be beyond both stops at once. The rule is checked candle by candle in test_newer.py.
    elif name == "alligator":
        above, below = (x[2] > x[1]) & (x[1] > x[0]), (x[2] < x[1]) & (x[1] < x[0])
    elif name == "gap_return":
        above, below = s.close > np.roll(x[0], 1), s.close < np.roll(x[1], 1)
    elif name in ("day_break", "structure"):
        above, below = s.close > x[0], s.close < x[1]
    elif name in ("rsi14", "rsi2", "stochastic", "connors"):
        low, high = i.levels
        above, below = (np.minimum(x[0], was) < low), (np.maximum(x[0], was) > high)
    elif name in ("momentum", "squeeze", "look_alike"):
        above, below = x[0] > 0, x[0] < 0
    elif name == "cci":
        above, below = x[0] > 100, x[0] < -100
    elif name == "band_return":
        above, below = s.close < (x[0] + x[1]) / 2, s.close > (x[0] + x[1]) / 2
    else:
        above, below = s.close > np.max(x, axis=0), s.close < np.min(x, axis=0)
        if name == "parabolic":
            above, below = s.high > x[0], s.low < x[0]
    assert (found[300:] != 0).any()
    assert above[300:][found[300:] > 0].all() and below[300:][found[300:] < 0].all()


def test_each_indicator_is_judged_in_the_same_simple_way():
    ctx = backtest.make_context(random_bars(900, 5, step=HOUR), "1h")
    found = np.nan_to_num(ind.INDICATORS["macd"].fn(ctx.s))
    signals = lab.signals(ctx, "macd")
    assert [s.index for s in signals] == [i for i in np.flatnonzero(found) if ctx.v.atr[i] > 0]
    for s in signals:
        way = 1 if s.side is Side.LONG else -1
        assert way == found[s.index] and s.reward == 1.0
        assert way * (ctx.s.close[s.index] - s.stop) == pytest.approx(2 * ctx.v.atr[s.index])
    assert len(lab.trades(ctx, "macd", GOLD.costs)) == len(backtest.simulate(ctx, signals, GOLD.costs, 1e9)) > 10


def test_the_many_year_table_is_complete_and_honest():
    check = lab.check()
    assert check["times"] == ["5m", "10m", "15m", "30m", "1h", "2h", "3h", "4h", "1d"]
    for market in check["markets"].values():
        assert set(market["table"]) == set(ind.INDICATORS) and market["from_ts"] < market["to_ts"]
        for row in market["table"].values():
            assert list(row) == check["times"]
            for c in row.values():
                assert c["low"] <= c["mean_r"] <= c["high"] and c["mean_r"] <= c["before_costs"] + 0.05
                told = (
                    "TOO_FEW" if c["trades"] < 100 else "EARNED" if c["low"] > 0 else "LOST" if c["high"] < 0 else "UNCLEAR"
                )
                assert c["verdict"] == told


def test_the_indicator_page_says_what_each_one_did_and_says_now(w):  # noqa: F811
    got = views.indicators(w.e, "DEMO-GOLD", "1h")
    a = w.e.analysis("DEMO-GOLD", "1h")
    assert [r["id"] for r in got["rows"]] == list(ind.INDICATORS) and got["group"] == "gold"
    for r in got["rows"]:
        found = np.nan_to_num(ind.INDICATORS[r["id"]].fn(a.context.s))
        at = int(np.flatnonzero(found)[-1])
        assert r["now"]["side"] == ("long" if found[at] > 0 else "short") and r["now"]["bars_ago"] == len(found) - 1 - at
        assert r["score"]["trades"] >= len(r["trades"]) and len(r["trades"]) <= 60
    assert w.e.insight("DEMO-GOLD", "1h") is w.e.insight("DEMO-GOLD", "1h"), "worked out once per candle"
    empty = views.indicators(w.e, "BTC-PERP", "1h")
    assert empty["rows"] == [] and empty["group"] == "crypto" and len(empty["about"]) == 40 and empty["since"] is None


def test_the_shown_signals_and_trades_are_the_ones_from_the_test(w):  # noqa: F811
    a = w.e.analysis("DEMO-GOLD", "5m")
    ts, close, free = a.context.s.ts, a.context.s.close, w.e.states["DEMO-GOLD"].inst.costs
    shown = {r["id"]: r for r in insight.look(a, w.e.states["DEMO-GOLD"].inst).rows}
    cut = 0
    for name, what in ind.INDICATORS.items():
        r, found = shown[name], np.nan_to_num(what.fn(a.context.s))
        at = int(np.flatnonzero(found)[-1])
        words = {"id": name, "name": what.name, "kind": what.kind, "what": what.what, "signal": what.signal}
        now = {"side": "long" if found[at] > 0 else "short", "bars_ago": len(ts) - 1 - at, "ts": ts[at], "price": close[at]}
        results = lab.trades(a.context, name, free)
        cut += len(results) > 60
        trades = [
            {"side": t.side, "from": ts[t.entry_index], "to": ts[t.exit_index], "entry": t.entry, "exit": t.exit,
             "stop": t.stop, "r": t.r, "reason": t.reason, "half_ts": None}
            for t in results
        ][-60:]  # fmt: skip
        assert r == words | {"now": now, "score": plan.score([t.r for t in results]), "trades": trades}
    assert cut, "at least one indicator had more trades than are shown"
    assert insight.agreement([{"trend": x} for x in (1, 1, 1, -1, -1, 0)]) == {"up": 3, "down": 2, "all": 6}


def test_one_line_of_the_timeframe_table_is_worked_out_by_hand():
    """300 calm candles between 99 and 101, then five that close 1 higher each, so every number can be checked on paper."""
    a = analyse(flat_then(101.0, 102.0, 103.0, 104.0, 105.0, calm=300), "4h", {}, GOLD.costs)
    rows = [{"now": {"side": s}} for s in ("long", "long", "short")] + [{"now": None}]
    f = insight._frame(a, GOLD, rows)
    size = a.context.v.atr[-1]
    assert (f["trend"], f["buys"], f["sells"], f["high"], f["low"]) == (1, 2, 1, 105.5, 99.0)
    assert f["move"] == pytest.approx(5 / size) and f["place"] == pytest.approx(6 / 6.5)
    # Slippage twice, the spread once, and a fee of 0.05% on the way in and on the way out, against a stop three candles away.
    assert f["cost"] == pytest.approx((0.1 + 0.1 + 0.1 + 2 * 105 * 0.0005) / (3 * size))
    assert f["closed_ts"] == 305 * H4 and f["restless"] == score.calm_rank(a.context.v.atr, a.context.s.close)[-1]


def test_a_falling_market_and_one_with_few_candles_in_the_timeframe_table():
    closes = (99.0, 98.0, 97.0, 96.0, 95.0)
    down = insight._frame(analyse(flat_then(*closes, calm=300), "4h", {}, GOLD.costs), GOLD, [])
    assert (down["trend"], down["high"], down["low"]) == (-1, 101.0, 94.5) and down["move"] < 0
    assert down["place"] == pytest.approx(0.5 / 6.5)
    assert analyse(flat_then(calm=59), "4h", {}, GOLD.costs) is None
    young = analyse(flat_then(99.0, calm=59), "4h", {}, GOLD.costs)
    f = insight._frame(young, GOLD, [])
    assert (f["trend"], f["restless"]) == (-1, None), "how restless it is needs 250 candles"
    assert f["cost"] > 0 and f["place"] == pytest.approx(0.5 / 2.5)
    asleep = analyse([Bar(i * H4, 100.0, 100.0, 100.0, 100.0, 0.0) for i in range(300)], "4h", {}, GOLD.costs)
    f = insight._frame(asleep, GOLD, [])
    assert (f["trend"], f["move"], f["place"], f["cost"], f["high"], f["low"]) == (0, None, None, None, 100.0, 100.0)
    rows = {r["id"]: r for r in insight.look(young, GOLD).rows}
    assert rows["golden_cross"]["now"] is None and rows["golden_cross"]["score"]["trades"] == 0


def test_a_reason_never_rests_on_a_missing_number():
    whole = [0.1, 0.5, 5.0, 1.5, 0.9, 0.03, 3.0, 55, 240, 5]
    missing = [np.nan, *whole[1:]]
    calm = [score.model()["median"][0], *whole[1:]]
    assert score.reasons(missing, 10) == score.reasons(calm, 10)
    assert "The market was calm before it" not in [r["text"] for r in score.reasons(missing)]


# --- what a year could look like ----------------------------------------------------------------------------
def test_a_year_drawn_from_equal_results_is_worked_out_by_hand(monkeypatch):
    fake = {
        "ideas": {
            "smart_breakout": {"results": [1.0] * 40, "per_year": 20.0},
            "trend_follow": {"results": [-1.0] * 40, "per_year": 20.0},
        }
    }
    monkeypatch.setattr(plan, "long_check", lambda: fake)
    insight.expect.cache_clear()
    up, down = insight.expect("smart_breakout", 1.0), insight.expect("trend_follow", 1.0)
    insight.expect.cache_clear()
    assert up["typical"] == up["bad"] == up["good"] == pytest.approx(1.01**20 - 1) and up["losing_year"] == up["fall"] == 0
    assert up["losing_run"] == 0 and up["points"][-1] == 20 and up["fan"][2][-1] == pytest.approx(1.01**20 - 1)
    assert down["fall"] == pytest.approx(1 - 0.99**20) and (down["losing_run"], down["losing_year"]) == (20, 1.0)


def test_more_risk_means_bigger_falls():
    insight.expect.cache_clear()
    calm, wild = (views.expect("smart_breakout", D(r)) for r in ("0.5", "2"))
    assert (
        0 < calm["bad_fall"] < wild["bad_fall"] and calm["losing_year"] < 0.5 and calm["bad"] < calm["typical"] < calm["good"]
    )
    assert calm["trades"] == round(plan.long_check()["ideas"]["smart_breakout"]["per_year"])


def test_the_newest_breakout_is_told_with_its_score_and_reasons(monkeypatch):
    bars = flat_then(*([100.0] * 200), 101.4)
    a = analyse(bars, "4h", same_view(bars, H4), GOLD.costs)
    told = plan._last_break(a)
    [b] = breakouts(a.context)[-1:]
    assert told["score"] == b.score and told["liked"] == (b.score >= 0.62) and told["side"] is Side.LONG
    assert told["ts"] == bars[-1].ts + H4 and told["price"] == 101.4 and len(told["reasons"]) == 3
    assert plan._last_break(analyse(bars, "4h", {}, GOLD.costs)) is None, "without all votes nothing is claimed"
    assert (told["needed"], told["liked"]) == (0.62, told["score"] >= 0.62)
    shown = {x["id"]: x for x in plan.plans(a, GOLD)}
    assert shown["smart_breakout"]["last_break"] == shown["trend_follow"]["last_break"] == told
    assert "last_break" not in shown["squeeze_breakout"] or shown["squeeze_breakout"]["last_break"] is None
    monkeypatch.setitem(score.model(), "threshold", told["score"])
    assert plan._last_break(a)["liked"], "a score right at the limit is good enough"


def test_the_losing_runs_written_on_the_settings_screen_are_the_measured_ones():
    root = Path(__file__).resolve().parents[1]
    ideas = json.loads((root / "marketmind/research/long_check.json").read_text(encoding="utf-8"))["ideas"]
    screen = (root / "ui/web/src/screens/Settings.tsx").read_text(encoding="utf-8")
    smart, often, trend = ideas["smart_breakout"], ideas["high_win_rate"], ideas["trend_follow"]
    for name, idea in (("Smart breakout", smart), ("High win rate", often)):
        a = idea["all"]
        assert a["losing_run"] == max(r["losing_run"] for r in idea["groups"].values()), "no group was worse"
        won = f"{name} won {a['win_rate'] * 100:.0f} of 100"
        assert won in screen and f"lost up to {a['losing_run']} in a row" in screen.split(won)[1][:40]
    a, worst = trend["all"], trend["groups"]["gold_broker"]["losing_run"]
    assert worst == max(r["losing_run"] for r in trend["groups"].values())
    assert f"Trend follow won {a['win_rate'] * 100:.0f} of 100 and lost up to {a['losing_run']} in a row" in screen
    assert f"{worst} on gold alone" in screen
