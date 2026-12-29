"""The research maths against numbers worked out by hand, or a second, plain way of doing the same sum."""

import math
from dataclasses import replace
from decimal import Decimal as D
from itertools import pairwise

import numpy as np
import pytest

from marketmind.core.instruments import INSTRUMENTS, CostModel
from marketmind.core.types import Bar, Trade
from marketmind.features import structure
from marketmind.features.orderflow import FlowStore, session_vwap, volume_profile
from marketmind.features.structure import Event
from marketmind.features.volatility import SQUEEZE_RANK, band_state, compute, to_series
from marketmind.research import backtest, forecast, stats
from marketmind.strategy import signals
from marketmind.strategy.signals import Params, Side, Signal
from tests.helpers import random_bars

H4 = 14_400_000
COSTS = CostModel("test", fee_bps=D(10), slippage=D("0.1"), assumed_spread=D("0.4"), holding_bps_per_8h=D(4))
LONG = Signal(0, Side.LONG, 95.0, 2.0, "")
SHORT = Signal(0, Side.SHORT, 105.0, 2.0, "")


def context(*rows):
    """Four-hour candles from (open, high, low, close). The first one is where the signal appears."""
    return backtest.make_context([Bar(i * H4, *map(float, r), 1.0) for i, r in enumerate([(100, 101, 99, 100), *rows])], "4h")


def run(signal_list, *rows, costs=COSTS):
    return backtest.simulate(context(*rows), signal_list, costs)


# --- one trade, by hand ----------------------------------------------------------------------------------
def test_long_trade_that_reaches_its_target():
    (t,) = run([LONG], (100, 105, 99, 104), (104, 111.1, 103, 111), (111, 112, 110, 111))
    # Buys at 100 + 0.2 + 0.1 = 100.3, risks 5.3, so the target is 110.9. It sells at the high less 0.2, which is just enough.
    paid = 100.3 * 0.001 + 110.9 * 0.001 + 100.3 * 0.0004 * 1  # two fees, and one 8-hour period for two candles
    assert (t.entry_index, t.exit_index, t.reason) == (1, 2, "TARGET")
    assert t.r == pytest.approx((10.6 - paid) / 5.3)
    assert run([LONG], (100, 105, 99, 104), (104, 111.0, 103, 111), (111, 111, 110, 111)) == [], "0.1 short: still open"


@pytest.mark.parametrize(("opened", "sold"), [(100, 105.1), (107, 107.3)])
def test_short_trade_that_is_stopped(opened, sold):
    """A jump past the stop costs more than the planned risk."""
    (t,) = run([SHORT], (100, 101, 99, 100), (opened, max(opened, 104.8), 99, 104))
    paid = 99.7 * 0.001 + sold * 0.001 + 99.7 * 0.0004
    assert (t.exit_index, t.reason) == (2, "STOP") and t.r == pytest.approx((99.7 - sold - paid) / 5.3)


def test_when_one_candle_touches_both_the_stop_counts():
    (t,) = run([LONG], (100, 120, 90, 118))
    assert t.reason == "STOP" and t.exit_index == 1 and t.r < -1


def test_time_limit():
    flat = [(100, 101, 99, 100)] * (backtest.MAX_HOLD - 1)
    (t,) = run([LONG], *flat, (100, 101, 99, 103))
    assert (t.entry_index, t.exit_index, t.reason) == (1, 96, "TIME")
    paid = 100.3 * 0.001 + 102.7 * 0.001 + 100.3 * 0.0004 * 48
    assert t.r == pytest.approx((102.7 - 100.3 - paid) / 5.3)
    assert run([LONG], *flat) == [], "a trade that is not finished is not a result"


def test_one_trade_at_a_time():
    quick = [(100, 120, 99.5, 118)] * 4
    later = [replace(LONG, index=i) for i in (3, 0, 1)]
    assert [t.entry_index for t in run(later, *quick)] == [1, 2, 4], "the next may start on the candle after the exit"
    slow = [(100, 101, 99, 100), (100, 120, 99, 118), (100, 120, 99, 118)]
    assert [t.entry_index for t in run([replace(LONG, index=i) for i in range(4)], *slow)] == [1, 3]
    assert run([replace(LONG, index=3)], *slow) == [], "no candle is left to enter on"


def test_costs_may_take_a_quarter_of_the_risk_and_no_more():
    ctx = context((100, 120, 99.5, 118))
    share = (0.6 + 195.3 * 0.001) / 5.3
    assert backtest.simulate(ctx, [LONG], COSTS, share + 1e-9) and not backtest.simulate(ctx, [LONG], COSTS, share - 1e-9)


# --- many trades -------------------------------------------------------------------------------------------
def test_summary_by_hand():
    r = [1.0, -1.0, -0.5, 2.0, -1.0, 0.0]
    s = stats.summarise(r)
    assert (s.trades, s.low, s.high) == (6, None, None), "no range from fewer than 20 trades"
    assert s.mean_r == pytest.approx(0.5 / 6) and s.win_rate == pytest.approx(2 / 6) and s.total_r == pytest.approx(0.5)
    assert s.profit_factor == pytest.approx(3 / 2.5) and s.worst_drop_r == pytest.approx(1.5)
    spread = math.sqrt(sum((x - 0.5 / 6) ** 2 for x in r) / 5)
    assert s.sharpe == pytest.approx(0.5 / 6 / spread)
    none = stats.summarise([])
    assert (none.trades, none.mean_r, none.win_rate, none.worst_drop_r, none.total_r) == (0, None, None, 0.0, 0.0)
    assert (none.low, none.high, none.profit_factor, none.sharpe) == (None,) * 4
    small = stats.summarise([0.5, 0.25, -0.25, 1.0])
    assert small.profit_factor == pytest.approx(7), "small wins are wins"
    wins = stats.summarise([1.0, 2.0, 1.5])
    assert wins.profit_factor is None and wins.worst_drop_r == 0 and stats.sharpe([1.0, 2.0]) is None
    assert stats.worst_drop([-1.0, -2.0, 5.0, -1.0]) == 3.0, "a loss from the very start counts"


def test_range_of_the_average_a_second_way():
    r = np.random.default_rng(5).normal(0.2, 1, 23).tolist()
    starts = np.random.default_rng(12345).integers(0, 23, (2000, 5))
    means = []
    for row in starts:
        picked = [r[(s + k) % 23] for s in row for k in range(5)][:23]
        means.append(sum(picked) / 23)
    low, high = stats.bootstrap_mean(r)
    assert low == pytest.approx(np.quantile(means, 0.025)) and high == pytest.approx(np.quantile(means, 0.975))
    s = stats.summarise(r)
    assert (s.low, s.high) == (low, high) and stats.bootstrap_mean(r[:19]) is None and stats.bootstrap_mean(r[:20])


def test_walk_forward_a_second_way():
    ctx, costs = backtest.make_context(random_bars(9000, 5), "15m"), INSTRUMENTS["XAUUSD"].costs
    w = backtest.walk_forward(ctx, signals.channel_breakout, costs)
    grid = [Params(stop, reward) for stop in (1.5, 2.5) for reward in (1.5, 2.0, 3.0)]
    runs = [backtest.simulate(ctx, signals.channel_breakout(ctx, p), costs) for p in grid]
    assert w.trial_sharpes == pytest.approx([stats.sharpe([t.r for t in x]) for x in runs])
    expected, chosen = [], []
    for start, end in pairwise([3600, 4500, 5400, 6300, 7200, 8100, 9000]):
        score = []
        for x in runs:
            known = [t.r for t in x if t.exit_index < start]
            score.append(sum(known) / len(known) if len(known) >= 20 else -99.0)
        best = score.index(max(score))
        chosen.append(grid[best])
        expected += [t for t in runs[best] if start <= t.entry_index < end]
    assert w.chosen == chosen and w.unseen == expected and len(expected) > 50


def test_too_little_past_uses_the_middle_setting():
    ctx = backtest.make_context(random_bars(1000, 5), "15m")
    few = lambda c, p: signals.channel_breakout(c, p)[::40]  # noqa: E731
    assert backtest.walk_forward(ctx, few, COSTS).chosen == [Params(1.5, 2.0)] * 6


# --- the verdict -------------------------------------------------------------------------------------------
def done(i, r):
    return backtest.Result(i, i + 1, r, "TIME", Side.LONG, 100.0, 101.0, 99.0)


def results(mean, n, seed=1):
    x = np.random.default_rng(seed).normal(0, 1, n)
    x = mean + (x - x.mean()) / x.std()
    return [done(400 + i, float(v)) for i, v in enumerate(x)]


@pytest.mark.parametrize(
    ("idea", "plain", "simple", "past", "verdict", "failed"),
    [
        ((0.5, 150), 0.1, 0.1, 0, "PASSED", set()),
        ((0.5, 100), 0.1, 0.1, 0, "PASSED", set()),
        ((0.5, 99), 0.1, 0.1, 0, "TOO_FEW_TRADES", {"enough"}),
        ((0.5, 150), 0.6, 0.1, 0, "NOT_PROVEN", {"filter"}),
        ((0.5, 150), 0.1, 0.6, 0, "NOT_PROVEN", {"simple"}),
        ((0.3, 150), 0.1, 0.1, 100_000, "NOT_PROVEN", {"luck"}),
        ((0.05, 150), 0.0, 0.0, 0, "NOT_PROVEN", {"above_zero", "luck"}),
        ((-0.2, 150), -0.5, -0.5, 0, "NOT_PROVEN", {"above_zero", "luck"}),
    ],
)
def test_every_part_of_the_verdict(monkeypatch, idea, plain, simple, past, verdict, failed):
    s = signals.STRATEGIES["squeeze_breakout"]
    paid = INSTRUMENTS["XAUUSD"].costs
    answers = {
        s.signals: results(*idea), s.without_filter: results(plain, 200), signals.channel_breakout: results(simple, 210),
        signals.random_entries: results(-0.1, 220),
    }  # fmt: skip

    def fake(ctx, fn, costs, choices=signals.GRID):
        found = answers[fn] if costs is paid else results(0.9, 130)
        assert costs is paid or [costs.fee_bps, costs.slippage, costs.assumed_spread, costs.holding_bps_per_8h] == [0] * 4
        return backtest.WalkForward(found, [Params(2.5, 3.0)], [0.1, 0.2])

    monkeypatch.setattr(backtest, "walk_forward", fake)
    bars = random_bars(1000, 2)
    r = backtest.study(backtest.Shared(bars, "15m"), s.id, paid, past)
    assert r["verdict"] == verdict and {t["id"] for t in r["tests"] if not t["passed"]} == failed
    assert [t["id"] for t in r["tests"]] == ["enough", "above_zero", "simple", "filter", "luck"]
    assert all(t["text"][0].isupper() for t in r["tests"]) and s.filter_name in r["tests"][3]["text"]
    counts = {k: v["trades"] for k, v in r["table"].items()}
    assert counts == {"idea": idea[1], "without_filter": 200, "simple_breakout": 210, "coin_flip": 220}
    assert r["before_costs"]["trades"] == 130 and r["before_costs"]["mean_r"] == pytest.approx(0.9)
    assert r["trials"] == past + 8 and r["new_trials"] == [0.1, 0.2] * 4
    assert r["chance_real"] == stats.deflated_sharpe([t.r for t in answers[s.signals]], past + 8)
    assert (r["unseen_from"], r["unseen_to"]) == (bars[400].ts, bars[-1].ts)
    assert (r["strategy"], r["timeframe"], r["costs"]) == (s.id, "15m", paid.name)
    assert r["chosen"] == [{"stop_atr": 2.5, "reward": 3.0}] and set(r["curves"]) == set(counts)
    assert r["curves"]["coin_flip"][-1] == (bars[401 + 219].ts, round(sum(t.r for t in results(-0.1, 220)), 3))


def test_curve_is_thinned_but_keeps_its_last_point():
    ctx = context(*[(100, 101, 99, 100)] * 1000)
    full = [done(i, 0.5) for i in range(299)]
    assert backtest._curve(full, ctx) == [((i + 1) * H4, (i + 1) * 0.5) for i in range(299)]
    long = [done(i, 0.5) for i in range(900)]
    thin = backtest._curve(long, ctx)
    assert thin[:2] == [(H4, 0.5), (4 * H4, 2.0)] and thin[-1] == (900 * H4, 450.0) and len(thin) == 301
    assert backtest._curve([], ctx) == []


# --- volume ------------------------------------------------------------------------------------------------
def profile(bottom):
    """Four price steps of 2 from 100 to 108. `bottom` is the volume of each of three candles in the lowest step."""
    rows = [(100, 101, bottom)] * 3 + [(102.5, 103.5, 5)] * 4 + [(104.5, 105, 3)] * 2 + [(100, 108, 8)]
    ignored = [Bar(99 * H4, 1, 500, 1, 1, 900.0, closed=False), Bar(98 * H4, 1, 500, 1, 1, 0.0)]
    return volume_profile([*(Bar(i * H4, a, b, a, b, float(v)) for i, (a, b, v) in enumerate(rows)), *ignored], bins=4)


def test_volume_profile_by_hand():
    p = profile(2)
    assert p.prices == [101, 103, 105, 107] and p.volumes == [8, 22, 8, 2] and p.poc == 103
    # 70% of 40 is 28. Both neighbours hold 8, and a tie goes up: 22 + 8 = 30 is enough.
    assert (p.value_low, p.value_high) == (102, 106)
    p = profile(3)
    assert p.volumes == [11, 22, 8, 2] and (p.value_low, p.value_high) == (100, 104), "the fuller side comes first"
    p = profile(20)
    assert p.volumes == [62, 22, 8, 2] and p.poc == 101 and (p.value_low, p.value_high) == (100, 104), "nothing below"
    flat = [Bar(i * H4, 5, 5, 5, 5, 1.0) for i in range(20)]
    assert volume_profile(flat) is None and volume_profile(random_bars(9)) is None and volume_profile(random_bars(10))
    assert len(volume_profile(random_bars(10)).prices) == 40


def test_average_price_of_the_day_by_hand():
    bars = [Bar(0, 1, 50, 1, 9, 100.0), Bar(H4, 10, 12, 9, 12, 2.0), Bar(2 * H4, 12, 15, 12, 15, 1.0)]
    bars.append(Bar(3 * H4, 1, 90, 1, 1, 50.0, closed=False))
    assert session_vwap(bars, H4) == pytest.approx((11 * 2 + 14 * 1) / 3)
    assert session_vwap(bars, 3 * H4) is None


def test_flow_by_hand():
    f = FlowStore(bucket=1.0, decimals=1)
    for i in range(199):
        assert f.add(Trade(i, i * 1000, 10.5, 1.0, buy=i % 2 == 0))
    assert f.large_trades() is None and f.large_trades(0.5) is None
    f.add(Trade(199, 199_000, 11.2, 7.0, buy=True))
    cut, big = f.large_trades(0.999)
    assert [t.id for t in big] == [199] and 1 < cut < 7
    assert f.large_trades()[0] == pytest.approx(np.quantile([1.0] * 199 + [7.0], 0.99))
    assert [m.ts for m in f.minutes] == [0, 60_000, 120_000, 180_000] and f.window(120_000) == (
        47.0,
        39.0,
    )
    (first, last) = f.bars(120_000)
    assert (first.ts, first.buy, first.sell, last.ts, last.buy, last.sell) == (0, 60, 60, 120_000, 47, 39)
    assert last.levels == {10.0: [40.0, 39.0], 11.0: [7.0, 0.0]}


# --- the yardsticks ----------------------------------------------------------------------------------------
def test_coin_flips_are_fair_and_always_the_same():
    ctx = backtest.make_context(random_bars(6000, 3), "15m")
    p = Params(2.5, 3.0)
    flips = signals.random_entries(ctx, p)
    assert flips == signals.random_entries(ctx, p) and 0.02 < len(flips) / 6000 < 0.04
    ups = sum(x.side is Side.LONG for x in flips)
    assert 0.4 < ups / len(flips) < 0.6 and min(x.index for x in flips) >= 14, "the first candles have no known volatility"
    for x in flips:
        away = 2.5 * ctx.v.atr[x.index]
        assert x.stop == pytest.approx(ctx.s.close[x.index] - (away if x.side is Side.LONG else -away)) and x.reward == 3.0
    assert {(x.index, x.side) for x in signals.random_entries(ctx, Params(1.5, 2.0))} == {(x.index, x.side) for x in flips}


def test_breakouts_carry_their_settings_and_a_reason():
    ctx, p = backtest.make_context(random_bars(3000, 3), "15m"), Params(2.5, 3.0)
    for rule in (signals.squeeze_breakout, signals.band_breakout, signals.channel_breakout):
        found = rule(ctx, p)
        assert {x.reward for x in found} == {3.0} and {x.side for x in found} == {Side.LONG, Side.SHORT}
        for x in found:
            words = ("above", "high") if x.side is Side.LONG else ("below", "low")
            assert any(w in x.reason for w in words) and x.reason.endswith(".")


NAN = float("nan")
assert 0.1 <= SQUEEZE_RANK < 0.5


@pytest.mark.parametrize(
    ("ranks", "b", "word"),
    [
        ([0.5] * 7 + [NAN], [0.5] * 8, "UNKNOWN"),
        ([0.5, 0.5, 0.1, 0.5, 0.5, 0.5, 0.5, 0.9], [0.5] * 7 + [1.01], "RELEASE_UP"),
        ([0.5, 0.5, 0.1, 0.5, 0.5, 0.5, 0.5, 0.9], [0.5] * 7 + [-0.01], "RELEASE_DOWN"),
        ([0.5, 0.1, 0.5, 0.5, 0.5, 0.5, 0.5, 0.9], [0.5] * 7 + [1.01], "WIDE"),  # the quiet spell is too long ago
        ([0.5] * 7 + [0.1], [0.5] * 7 + [1.01], "SQUEEZE"),  # quiet only now: nothing to be released from
        ([0.5, 0.5, 0.1, 0.5, 0.5, 0.5, 0.5, 0.79], [0.5] * 7 + [1.0], "NORMAL"),
        ([0.9] * 8, [0.5] * 5 + [0.81] * 3, "WALKING_UP"),
        ([0.9] * 8, [0.5] * 5 + [0.8, 0.9, 0.9], "WIDE"),
        ([0.9] * 8, [0.5] * 5 + [0.19] * 3, "WALKING_DOWN"),
        ([0.8] * 8, [0.5] * 5 + [0.2, 0.1, 0.1], "WIDE"),
        ([0.79] * 8, [0.5] * 8, "NORMAL"),
    ],
)
def test_every_word_for_the_bands(ranks, b, word):
    s = to_series(random_bars(8))
    v = replace(compute(s), bandwidth_rank=np.array(ranks), percent_b=np.array(b))
    assert band_state(s, v) == word


def test_a_skipped_signal_does_not_stop_the_next_one():
    quick = [(100, 120, 99.5, 118)] * 4
    past_its_stop = replace(LONG, stop=101.0)
    assert [t.entry_index for t in run([past_its_stop, replace(LONG, index=1)], *quick)] == [2]


@pytest.mark.parametrize("with_trend", [True, False])
def test_sweeps_by_hand(with_trend):
    s = to_series(random_bars(60, 2))
    atr, fast, slow = np.full(60, 4.0), np.full(60, 10.0), np.full(60, 9.0)
    fast[40:], slow[10], atr[20], atr[22] = 8.0, np.nan, np.nan, 0.0
    v = replace(compute(s), atr=atr, ema_fast=fast, ema_slow=slow)
    kinds = [(5, "SWEEP_LOW"), (6, "BOS"), (10, "SWEEP_LOW"), (12, "SWEEP_HIGH"), (20, "SWEEP_LOW"), (22, "SWEEP_LOW"),
             (45, "SWEEP_HIGH"), (50, "SWEEP_LOW")]  # fmt: skip
    step = int(s.ts[1] - s.ts[0])
    events = [Event(k, "", 0, int(s.ts[i]) + step, 0.0) for i, k in kinds]
    ctx = signals.Context(s, v, events, step)
    found = (signals.sweep_with_trend if with_trend else signals.sweep_any)(ctx, Params(2.0, 3.0))
    # A dip needs a rising trend and a poke needs a falling one. Bars with unknown volatility never count.
    assert [x.index for x in found] == ([5, 45] if with_trend else [5, 10, 12, 45, 50])
    for x in found:
        up = (x.index, "SWEEP_LOW") in kinds
        assert x.side is (Side.LONG if up else Side.SHORT) and x.reward == 3.0
        assert x.stop == pytest.approx(s.low[x.index] - 2 if up else s.high[x.index] + 2), (
            "a quarter of 2 x 4 beyond the wick"
        )
        assert ("below a recent low" if up else "above a recent high") in x.reason
        assert x.reason.endswith(" in the direction of the trend." if with_trend else "it.")


def test_allowance_for_luck_a_second_way():
    r = [1.0, -0.5, 0.3, 2.0, -1.0, 0.8, 0.1, -0.2, 1.4, -1.0, 0.6, 0.9, -0.4, 3.0, -1.0, 0.2, 0.7, -0.6, 1.1, 0.4]
    n, mean = 20, sum(r) / 20
    m2, m3, m4 = (sum((x - mean) ** k for x in r) / n for k in (2, 3, 4))
    s = mean / math.sqrt(m2 * n / (n - 1))
    normal = stats.NORMAL
    luck = 0.5772156649 * normal.inv_cdf(1 - 1 / (50 * math.e)) + (1 - 0.5772156649) * normal.inv_cdf(0.98)
    wide = math.sqrt(1 - m3 / m2**1.5 * s + (m4 / m2**2 - 1) / 4 * s * s)
    assert stats.expected_best_sharpe(50, n) == pytest.approx(luck / math.sqrt(19))
    assert stats.deflated_sharpe(r, 50) == pytest.approx(normal.cdf((s - luck / math.sqrt(19)) * math.sqrt(19) / wide))
    assert stats.expected_best_sharpe(1, n) == 0 and stats.expected_best_sharpe(2, n) > 0
    assert stats.deflated_sharpe(r[:19], 50) is None and stats.deflated_sharpe([0.5] * 30, 50) is None


def test_what_the_range_model_looks_at():
    vol = np.arange(30.0)
    monday = 4 * forecast.DAY  # 1 January 1970 was a Thursday
    x = forecast._features(vol, 25, monday)
    assert x.tolist() == [1.0, 24.0, 22.0, 13.5, 0, 0, 1], "yesterday, five days, 22 days, and the Monday flag"
    flags = [forecast._features(vol, 25, monday + d * forecast.DAY)[4:].tolist() for d in range(1, 7)]
    assert flags == [[0, 0, 0]] * 4 + [[1, 0, 0], [0, 1, 0]]


def test_the_two_simple_guesses_the_range_is_scored_against():
    rng = np.random.default_rng(6)
    n = 160
    span = rng.normal(-4, 0.4, n)
    table = np.log(np.exp(span)[:, None] * np.linspace(0.2, 1, 96))
    days = forecast.Days([d * forecast.DAY for d in range(n)], span + rng.normal(0, 0.1, n), span, table)
    m = forecast.RangeModel(days)
    assert m.for_day == n * forecast.DAY and len(m.guess) == n - 120 + 1
    np.testing.assert_allclose(m.simple[0], span[119:159])
    np.testing.assert_allclose(m.simple[1], [np.mean([span[t - 7 * w] for w in (1, 2, 3, 4)]) for t in range(120, n)])
    np.testing.assert_array_equal(m.actual, span[120:])
    f = m.update([])
    misses = m.actual - m.guess[:-1]
    assert f.error == pytest.approx(math.sqrt(np.mean(misses**2)))
    assert f.naive_error == pytest.approx(min(math.sqrt(np.mean((m.actual - s) ** 2)) for s in m.simple))
    assert f.typical_pct == pytest.approx(math.exp(m.guess[-1] + np.median(misses)) * 100)
    assert f.wide_pct == pytest.approx(math.exp(m.guess[-1] + np.quantile(misses, 0.8)) * 100)
    held = [misses[t] <= np.quantile(misses[:t], 0.8) for t in range(30, 40)]
    assert f.inside_wide == pytest.approx(np.mean(held)) and f.better_than_naive == (f.error < f.naive_error)


def events_the_plain_way(s, atr, step):
    """Every mark on the chart from its definition, looking the answer up afresh for each candle."""
    n, ts, o, h, lo, c = len(s), s.ts, s.open, s.high, s.low, s.close
    out, trend, trends = [], 0, []
    tops = [j for j in range(2, n - 2) if h[j] > max(h[j - 2 : j]) and h[j] >= max(h[j + 1 : j + 3])]
    dips = [j for j in range(2, n - 2) if lo[j] < min(lo[j - 2 : j]) and lo[j] <= min(lo[j + 1 : j + 3])]
    for i in range(n):
        done = ts[i] + step
        for name, points, x in (("HIGH", tops, h), ("LOW", dips, lo)):
            if i - 2 in points:
                out.append((f"SWING_{name}", "none", ts[i - 2], done, x[i - 2], None, None))
                earlier = [k for k in points if k < i - 2][-5:]
                if not np.isnan(atr[i]) and any(abs(x[i - 2] - x[k]) <= 0.1 * atr[i] for k in earlier):
                    out.append((f"EQUAL_{name}S", "none", ts[i - 2], done, x[i - 2], None, None))
        for points, x, sign in ((tops, h, 1), (dips, lo, -1)):
            seen = [j for j in points if j + 2 <= i]
            if not seen:
                continue
            level, since = x[seen[-1]], range(seen[-1] + 2, i)
            if any(sign * (c[k] - level) > 0 for k in since) or sign * (x[i] - level) <= 0:
                continue
            if sign * (c[i] - level) > 0:
                way = "up" if sign > 0 else "down"
                out.append(("CHOCH" if trend == -sign else "BOS", way, ts[seen[-1]], done, level, None, None))
                trend = sign
                against = [m for m in range(max(0, i - structure.BLOCK_LOOKBACK), i) if sign * (o[m] - c[m]) > 0]
                if against:
                    m = against[-1]
                    out.append(("ORDER_BLOCK", way, ts[m], done, c[m], lo[m], h[m]))
            elif not any(sign * (x[k] - level) > 0 for k in since):
                low, high = (None, h[i]) if sign > 0 else (lo[i], None)
                kind = ("SWEEP_HIGH", "down") if sign > 0 else ("SWEEP_LOW", "up")
                out.append((*kind, ts[i], done, level, low, high))
        if i >= 2 and atr[i] > 0:
            if lo[i] - h[i - 2] >= structure.GAP_ATR * atr[i]:
                out.append(("FVG", "up", ts[i - 1], done, h[i - 2], h[i - 2], lo[i]))
            elif lo[i - 2] - h[i] >= structure.GAP_ATR * atr[i]:
                out.append(("FVG", "down", ts[i - 1], done, lo[i - 2], h[i], lo[i - 2]))
        trends.append(trend)
    return out, trends


@pytest.mark.parametrize("seed", range(5))
def test_chart_marks_a_second_way(seed):
    s = to_series(random_bars(500, seed))
    atr, step = compute(s).atr, int(s.ts[1] - s.ts[0])
    events, trend = structure.compute(s, atr, step)
    expected, trends = events_the_plain_way(s, atr, step)
    found = [(e.kind, e.direction, e.event_ts, e.confirm_ts, e.price, e.low, e.high) for e in events]
    assert sorted(found, key=str) == sorted(
        ((*map(lambda v: v.item() if hasattr(v, "item") else v, x),) for x in expected), key=str
    )
    assert trend.tolist() == trends and len({e.kind for e in events}) == 10
    # A zone ends with the first candle that trades through its far side. Only the newest open zones are followed.
    followed = []
    for i in range(500):
        still = []
        for z in followed:
            gone = s.low[i] <= z.low if z.direction == "up" else s.high[i] >= z.high
            if gone:
                assert z.ended_ts == s.ts[i] + step
            else:
                still.append(z)
        dropped, followed = still[: -structure.MAX_ZONES], still[-structure.MAX_ZONES :]
        assert all(z.ended_ts is None for z in dropped)
        followed += [e for e in events if e.kind in ("ORDER_BLOCK", "FVG") and e.confirm_ts == s.ts[i] + step]
    assert all(z.ended_ts is None for z in followed)
