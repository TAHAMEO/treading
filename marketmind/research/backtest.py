"""Backtest and walk-forward test. Uses the live signal code, the live fill simulator and the live cost limit."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from decimal import Decimal
from itertools import pairwise
from typing import Any

import numpy as np

from marketmind.core.instruments import CostModel
from marketmind.core.types import TIMEFRAMES, Bar, Side
from marketmind.features import structure, volatility
from marketmind.features.volatility import Series
from marketmind.paper import fills
from marketmind.research import stats
from marketmind.strategy import score
from marketmind.strategy.signals import (
    GRID,
    STRATEGIES,
    Context,
    Params,
    Signal,
    SignalFn,
    channel_breakout,
    random_entries,
)

MAX_HOLD = 96
FOLDS = 6
FIRST_TRAIN = 0.4
MIN_TRAIN_TRADES = 20
MIN_TEST_TRADES = 100


@dataclass(frozen=True, slots=True)
class Result:
    entry_index: int
    exit_index: int
    r: float
    reason: str
    side: Side
    entry: float
    exit: float
    stop: float
    half_index: int | None = None
    """The candle in which half was sold early, if that happened."""


def make_context(bars: Sequence[Bar], timeframe: str, frames: Mapping[str, Series] | None = None) -> Context:
    s = volatility.to_series(bars)
    v = volatility.compute(s)
    events, _ = structure.compute(s, v.atr, TIMEFRAMES[timeframe])
    frames = frames or {}
    votes = score.votes(s.ts + TIMEFRAMES[timeframe], frames)
    return Context(s, v, events, TIMEFRAMES[timeframe], votes, frames=frames)


def simulate(
    ctx: Context, signals: Sequence[Signal], costs: CostModel, max_cost_share: float = 0.25, keep_open: bool = False
) -> list[Result]:
    """One trade at a time. Entry at the next candle's open. Results are in R: 1 R is the planned risk.

    A trade still running on the last candle is left out, or with `keep_open` added last, valued at the last close.
    """
    atr = ctx.v.atr.tolist()
    o, h, lo, c = (a.tolist() for a in (ctx.s.open, ctx.s.high, ctx.s.low, ctx.s.close))
    half_spread, slip = float(costs.assumed_spread) / 2, float(costs.slippage)
    bps, hold_bps = float(costs.fee_bps), float(costs.holding_bps_per_8h)
    out: list[Result] = []
    free_from = 0
    for sig in sorted(signals, key=lambda x: x.index):
        i = sig.index + 1
        if i >= len(o) or i < free_from:
            continue
        is_long = sig.side is Side.LONG
        entry = fills.entry_price(is_long, o[i], half_spread, slip)
        risk = entry - sig.stop if is_long else sig.stop - entry
        if risk <= 0:
            continue
        round_trip = 2 * half_spread + 2 * slip + (entry + sig.stop) * bps / 10_000
        if round_trip / risk > max_cost_share:
            continue
        target, stop, best, end = None, sig.stop, c[sig.index], len(o)
        if not sig.trail:
            target = entry + sig.reward * risk if is_long else entry - sig.reward * risk
            end = min(i + MAX_HOLD, end)
        half = entry + sig.half * risk if is_long else entry - sig.half * risk
        half_index: int | None = None
        exit_: tuple[float, str] | None = None
        j = i
        for j in range(i, end):
            exit_ = fills.exit_on_range(is_long, stop, target, o[j], h[j], lo[j], half_spread, slip)
            if exit_:
                break
            if sig.half and half_index is None and fills.reached(is_long, half, h[j], lo[j], half_spread):
                half_index = j
                stop = max(stop, entry) if is_long else min(stop, entry)
            if sig.trail:
                best = max(best, c[j]) if is_long else min(best, c[j])
                stop = fills.moved_stop(is_long, stop, best, sig.trail * atr[j])
        if exit_ is None:
            timed_out = not sig.trail and j == i + MAX_HOLD - 1
            if not timed_out and not keep_open:
                break
            exit_ = fills.exit_price(is_long, c[j], half_spread, slip), "TIME" if timed_out else "OPEN"
        price, reason = exit_
        parts = [(price, 1.0, j)] if half_index is None else [(half, 0.5, half_index), (price, 0.5, j)]
        won = 0.0
        for at, units, k in parts:
            periods = (k - i + 1) * ctx.timeframe_ms / fills.EIGHT_HOURS
            paid = fills.fee(entry, units, bps) + fills.fee(at, units, bps)
            won += fills.gross_pnl(is_long, entry, at, units) - paid - fills.holding_cost(entry, units, hold_bps, periods)
        out.append(Result(i, j, won / risk, reason, sig.side, entry, price, stop, half_index))
        free_from = j + 1
    return out


@dataclass(frozen=True, slots=True)
class WalkForward:
    unseen: list[Result]
    chosen: list[Params]
    trial_sharpes: list[float]


def walk_forward(ctx: Context, fn: SignalFn, costs: CostModel, choices: Sequence[Params] = GRID) -> WalkForward:
    """Pick settings on the past only, then test on the next unseen stretch. Repeat, and keep only unseen results."""
    n = len(ctx.s)
    ctx = replace(ctx, costs=costs)
    runs = {p: simulate(ctx, fn(ctx, p), costs) for p in choices}
    trials = [x for x in (stats.sharpe([t.r for t in r]) for r in runs.values()) if x is not None]
    edges = np.linspace(int(n * FIRST_TRAIN), n, FOLDS + 1).astype(int).tolist()
    unseen: list[Result] = []
    chosen = []
    for start, end in pairwise(edges):
        best, best_mean = choices[min(1, len(choices) - 1)], -np.inf
        for p, results in runs.items():
            train = [t.r for t in results if t.exit_index < start]
            if len(train) >= MIN_TRAIN_TRADES and float(np.mean(train)) > best_mean:
                best, best_mean = p, float(np.mean(train))
        chosen.append(best)
        unseen += [t for t in runs[best] if start <= t.entry_index < end]
    return WalkForward(unseen, chosen, trials)


class Shared:
    """One market and candle length. Tests that need the same candles, features or yardsticks share them."""

    def __init__(self, bars: Sequence[Bar], timeframe: str, frames: Mapping[str, Series] | None = None) -> None:
        self.timeframe = timeframe
        self.ctx = make_context(bars, timeframe, frames)
        self._done: dict[tuple[SignalFn, CostModel, Sequence[Params]], WalkForward] = {}

    def walk(self, fn: SignalFn, costs: CostModel, choices: Sequence[Params] = GRID) -> WalkForward:
        key = (fn, costs, choices)
        if key not in self._done:
            self._done[key] = walk_forward(self.ctx, fn, costs, choices)
        return self._done[key]


def _curve(results: Sequence[Result], ctx: Context, points: int = 300) -> list[tuple[int, float]]:
    total, out = 0.0, []
    for t in results:
        total += t.r
        out.append((int(ctx.s.ts[t.exit_index]), round(total, 3)))
    step = max(1, len(out) // points)
    return out[::step] + ([out[-1]] if out and (len(out) - 1) % step else [])


def study(shared: Shared, strategy_id: str, costs: CostModel, past_trials: int) -> dict[str, Any]:
    """The full test for one idea, against its unfiltered version and the yardsticks, on the same unseen data."""
    strategy = STRATEGIES[strategy_id]
    ctx, timeframe = shared.ctx, shared.timeframe
    runs = {
        "idea": shared.walk(strategy.signals, costs, strategy.choices),
        "without_filter": shared.walk(strategy.without_filter, costs, strategy.choices),
        "simple_breakout": shared.walk(channel_breakout, costs),
        "coin_flip": shared.walk(random_entries, costs),
    }
    new_trials = [x for w in runs.values() for x in w.trial_sharpes]
    table = {name: stats.summarise([t.r for t in w.unseen]) for name, w in runs.items()}
    idea = table["idea"]
    chance = stats.deflated_sharpe([t.r for t in runs["idea"].unseen], past_trials + len(new_trials))
    zero = Decimal(0)
    free = CostModel("none", fee_bps=zero, slippage=zero, assumed_spread=zero, holding_bps_per_8h=zero)
    before_costs = stats.summarise([t.r for t in shared.walk(strategy.signals, free, strategy.choices).unseen])

    def beats(name: str) -> bool:
        other = table[name].mean_r
        return idea.mean_r is not None and idea.mean_r > (other if other is not None else 0.0)

    tests = [
        ("enough", f"At least {MIN_TEST_TRADES} unseen trades", idea.trades >= MIN_TEST_TRADES),
        (
            "above_zero",
            "Better than not trading, even at the low end of the range",
            idea.low is not None and idea.low > 0,
        ),
        ("simple", "Better than a simple breakout rule", beats("simple_breakout")),
        ("filter", f"Better with {strategy.filter_name} than without it", beats("without_filter")),
        ("luck", "Unlikely to be luck, counting every idea tried", chance is not None and chance >= 0.95),
    ]
    proven = all(ok for _, _, ok in tests)
    if proven:
        verdict = "PASSED"
    elif idea.trades < MIN_TEST_TRADES:
        verdict = "TOO_FEW_TRADES"
    else:
        verdict = "NOT_PROVEN"
    test_from = int(len(ctx.s) * FIRST_TRAIN)
    return {
        "strategy": strategy_id,
        "timeframe": timeframe,
        "costs": costs.name,
        "verdict": verdict,
        "tests": [{"id": i, "text": t, "passed": ok} for i, t, ok in tests],
        "table": {k: v.to_dict() for k, v in table.items()},
        "before_costs": before_costs.to_dict(),
        "chance_real": chance,
        "trials": past_trials + len(new_trials),
        "new_trials": new_trials,
        "unseen_from": int(ctx.s.ts[test_from]),
        "unseen_to": int(ctx.s.ts[-1]),
        "curves": {k: _curve(w.unseen, ctx) for k, w in runs.items()},
        "chosen": [{"stop_atr": p.stop_atr, "reward": p.reward} for p in runs["idea"].chosen],
    }
