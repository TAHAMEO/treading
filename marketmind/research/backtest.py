"""Backtest and walk-forward test. Uses the live signal code, the live fill simulator and the live cost limit."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from decimal import Decimal
from itertools import pairwise
from typing import Any

import numpy as np

from marketmind.core.instruments import CostModel
from marketmind.core.types import TIMEFRAMES, Bar, Side
from marketmind.features import structure, volatility
from marketmind.paper import fills
from marketmind.research import stats
from marketmind.strategy.signals import (
    STRATEGIES,
    Context,
    Params,
    Signal,
    SignalFn,
    channel_breakout,
    random_entries,
)

MAX_HOLD = 96
GRID = tuple(Params(stop, reward) for stop in (1.5, 2.5) for reward in (1.5, 2.0, 3.0))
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


def make_context(bars: Sequence[Bar], timeframe: str) -> Context:
    s = volatility.to_series(bars)
    v = volatility.compute(s)
    events, _ = structure.compute(s, v.atr, TIMEFRAMES[timeframe])
    return Context(s, v, events, TIMEFRAMES[timeframe])


def simulate(ctx: Context, signals: Sequence[Signal], costs: CostModel, max_cost_share: float = 0.25) -> list[Result]:
    """One trade at a time. Entry at the next candle's open. Results are in R: 1 R is the planned risk."""
    o, h, lo, c = (a.tolist() for a in (ctx.s.open, ctx.s.high, ctx.s.low, ctx.s.close))
    half, slip = float(costs.assumed_spread) / 2, float(costs.slippage)
    bps, hold_bps = float(costs.fee_bps), float(costs.holding_bps_per_8h)
    out: list[Result] = []
    free_from = 0
    for sig in sorted(signals, key=lambda x: x.index):
        i = sig.index + 1
        if i >= len(o) or i < free_from:
            continue
        is_long = sig.side is Side.LONG
        entry = fills.entry_price(is_long, o[i], half, slip)
        risk = entry - sig.stop if is_long else sig.stop - entry
        if risk <= 0:
            continue
        round_trip = 2 * half + 2 * slip + (entry + sig.stop) * bps / 10_000
        if round_trip / risk > max_cost_share:
            continue
        target = entry + sig.reward * risk if is_long else entry - sig.reward * risk
        exit_: tuple[float, str] | None = None
        j = i
        last = min(i + MAX_HOLD, len(o)) - 1
        for j in range(i, last + 1):
            exit_ = fills.exit_on_range(is_long, sig.stop, target, o[j], h[j], lo[j], half, slip)
            if exit_:
                break
        if exit_ is None:
            if j < i + MAX_HOLD - 1:
                break
            exit_ = fills.exit_price(is_long, c[j], half, slip), "TIME"
        price, reason = exit_
        periods = (j - i + 1) * ctx.timeframe_ms / fills.EIGHT_HOURS
        paid = fills.fee(entry, 1.0, bps) + fills.fee(price, 1.0, bps) + fills.holding_cost(entry, 1.0, hold_bps, periods)
        out.append(Result(i, j, (fills.gross_pnl(is_long, entry, price, 1.0) - paid) / risk, reason))
        free_from = j + 1
    return out


@dataclass(frozen=True, slots=True)
class WalkForward:
    unseen: list[Result]
    chosen: list[Params]
    trial_sharpes: list[float]


def walk_forward(ctx: Context, fn: SignalFn, costs: CostModel) -> WalkForward:
    """Pick settings on the past only, then test on the next unseen stretch. Repeat, and keep only unseen results."""
    n = len(ctx.s)
    runs = {p: simulate(ctx, fn(ctx, p), costs) for p in GRID}
    trials = [x for x in (stats.sharpe([t.r for t in r]) for r in runs.values()) if x is not None]
    edges = np.linspace(int(n * FIRST_TRAIN), n, FOLDS + 1).astype(int).tolist()
    unseen: list[Result] = []
    chosen = []
    for start, end in pairwise(edges):
        best, best_mean = GRID[1], -np.inf
        for p, results in runs.items():
            train = [t.r for t in results if t.exit_index < start]
            if len(train) >= MIN_TRAIN_TRADES and float(np.mean(train)) > best_mean:
                best, best_mean = p, float(np.mean(train))
        chosen.append(best)
        unseen += [t for t in runs[best] if start <= t.entry_index < end]
    return WalkForward(unseen, chosen, trials)


def _curve(results: Sequence[Result], ctx: Context, points: int = 300) -> list[tuple[int, float]]:
    total, out = 0.0, []
    for t in results:
        total += t.r
        out.append((int(ctx.s.ts[t.exit_index]), round(total, 3)))
    step = max(1, len(out) // points)
    return out[::step] + ([out[-1]] if out and (len(out) - 1) % step else [])


def study(
    bars: Sequence[Bar], timeframe: str, strategy_id: str, costs: CostModel, past_trials: Sequence[float]
) -> dict[str, Any]:
    """The full test for one idea, against its unfiltered version and the yardsticks, on the same unseen data."""
    strategy = STRATEGIES[strategy_id]
    ctx = make_context(bars, timeframe)
    runs = {
        "idea": walk_forward(ctx, strategy.signals, costs),
        "without_filter": walk_forward(ctx, strategy.without_filter, costs),
        "simple_breakout": walk_forward(ctx, channel_breakout, costs),
        "coin_flip": walk_forward(ctx, random_entries, costs),
    }
    new_trials = [x for w in runs.values() for x in w.trial_sharpes]
    table = {name: stats.summarise([t.r for t in w.unseen]) for name, w in runs.items()}
    idea = table["idea"]
    chance = stats.deflated_sharpe([t.r for t in runs["idea"].unseen], [*past_trials, *new_trials])
    zero = Decimal(0)
    free = CostModel("none", fee_bps=zero, slippage=zero, assumed_spread=zero, holding_bps_per_8h=zero)
    before_costs = stats.summarise([t.r for t in walk_forward(ctx, strategy.signals, free).unseen])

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
        "trials": len(past_trials) + len(new_trials),
        "new_trials": new_trials,
        "unseen_from": int(ctx.s.ts[test_from]),
        "unseen_to": int(ctx.s.ts[-1]),
        "curves": {k: _curve(w.unseen, ctx) for k, w in runs.items()},
        "chosen": [{"stop_atr": p.stop_atr, "reward": p.reward} for p in runs["idea"].chosen],
    }
