"""The research maths against numbers worked out by hand, or a second, plain way of doing the same sum."""

import math
from dataclasses import replace
from decimal import Decimal as D
from itertools import pairwise

import numpy as np
import pytest

from marketmind.core.instruments import INSTRUMENTS, CostModel
from marketmind.core.types import Bar
from marketmind.features.volatility import SQUEEZE_RANK, band_state, compute, to_series
from marketmind.research import backtest, stats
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
def results(mean, n, seed=1):
    x = np.random.default_rng(seed).normal(0, 1, n)
    x = mean + (x - x.mean()) / x.std()
    return [backtest.Result(400 + i, 401 + i, float(v), "TIME") for i, v in enumerate(x)]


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

    def fake(ctx, fn, costs):
        found = answers[fn] if costs is paid else results(0.9, 130)
        assert costs is paid or [costs.fee_bps, costs.slippage, costs.assumed_spread, costs.holding_bps_per_8h] == [0] * 4
        return backtest.WalkForward(found, [Params(2.5, 3.0)], [0.1, 0.2])

    monkeypatch.setattr(backtest, "walk_forward", fake)
    bars = random_bars(1000, 2)
    r = backtest.study(bars, "15m", s.id, paid, past)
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
    full = [backtest.Result(i, i + 1, 0.5, "TIME") for i in range(299)]
    assert backtest._curve(full, ctx) == [((i + 1) * H4, (i + 1) * 0.5) for i in range(299)]
    long = [backtest.Result(i, i + 1, 0.5, "TIME") for i in range(900)]
    thin = backtest._curve(long, ctx)
    assert thin[:2] == [(H4, 0.5), (4 * H4, 2.0)] and thin[-1] == (900 * H4, 450.0) and len(thin) == 301
    assert backtest._curve([], ctx) == []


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
