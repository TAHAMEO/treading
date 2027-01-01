"""The trading ideas under test, their unfiltered versions, and simple yardsticks.

Live setups and backtests call the same functions, so what is tested is what is shown.
"""

from __future__ import annotations

import math
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field

import numpy as np
from numpy.typing import NDArray

from marketmind.core.instruments import INSTRUMENTS, CostModel
from marketmind.core.types import Side
from marketmind.features.structure import Event
from marketmind.features.volatility import SQUEEZE_RANK, F, Series, Volatility, rolling_max, rolling_min
from marketmind.strategy import high_win, score


@dataclass(frozen=True, slots=True)
class Signal:
    index: int
    side: Side
    stop: float
    reward: float
    reason: str
    trail: float = 0.0
    """Above zero: no target and no time limit. The stop follows the best close, this many ATR behind it."""
    half: float = 0.0
    """Above zero: half is sold when the trade is this many times its risk ahead, and the stop moves to the entry."""
    score: float | None = None


@dataclass(frozen=True, slots=True)
class Params:
    stop_atr: float = 1.5
    reward: float = 2.0


@dataclass(frozen=True, slots=True)
class Context:
    s: Series
    v: Volatility
    events: list[Event]
    timeframe_ms: int
    votes: Mapping[str, F] = field(default_factory=dict)
    """Which side of its average each bigger or smaller candle length was on, at every candle. See score.py."""
    costs: CostModel = INSTRUMENTS["XAUUSD"].costs
    frames: Mapping[str, Series] = field(default_factory=dict)
    """The closed candles of those same candle lengths."""
    memory: dict[CostModel, list[tuple[int, int, str, float]]] = field(default_factory=dict, compare=False)

    @property
    def votes_known(self) -> NDArray[np.bool_]:
        """Where every voting candle length had something to say."""
        if any(f not in self.votes for f in score.FRAMES):
            return np.zeros(len(self.s), dtype=np.bool_)
        return np.asarray(np.all([np.isfinite(self.votes[f]) for f in score.FRAMES], axis=0), dtype=np.bool_)


GRID = tuple(Params(stop, reward) for stop in (1.5, 2.5) for reward in (1.5, 2.0, 3.0))
SignalFn = Callable[[Context, Params], list[Signal]]


def _band_breakout(ctx: Context, p: Params, need_squeeze: bool) -> list[Signal]:
    s, v = ctx.s, ctx.v
    out: list[Signal] = []
    if len(s) < 7:
        return out
    # Comparisons with an unknown value are false, so unknown bars drop out here.
    b, before, known = v.percent_b[1:], v.percent_b[:-1], v.atr[1:] > 0
    up, down = known & (b > 1) & (before <= 1), known & (b < 0) & (before >= 0)
    for i in (np.flatnonzero(up | down) + 1).tolist():
        if i < 6:
            continue
        a = float(v.atr[i])
        if need_squeeze:
            window = v.bandwidth_rank[i - 5 : i]
            if np.isnan(window).any() or not (window <= SQUEEZE_RANK).any():
                continue
        close = float(s.close[i])
        lead = "After a quiet spell, price" if need_squeeze else "Price"
        if up[i - 1]:
            out.append(Signal(i, Side.LONG, close - p.stop_atr * a, p.reward, f"{lead} closed above the upper band."))
        else:
            out.append(Signal(i, Side.SHORT, close + p.stop_atr * a, p.reward, f"{lead} closed below the lower band."))
    return out


def squeeze_breakout(ctx: Context, p: Params) -> list[Signal]:
    return _band_breakout(ctx, p, need_squeeze=True)


def band_breakout(ctx: Context, p: Params) -> list[Signal]:
    return _band_breakout(ctx, p, need_squeeze=False)


def _sweep(ctx: Context, p: Params, with_trend: bool) -> list[Signal]:
    s, v = ctx.s, ctx.v
    index = {int(t) + ctx.timeframe_ms: i for i, t in enumerate(s.ts)}
    out = []
    for e in ctx.events:
        if e.kind not in ("SWEEP_LOW", "SWEEP_HIGH"):
            continue
        i = index[e.confirm_ts]
        a, fast, slow = v.atr[i], v.ema_fast[i], v.ema_slow[i]
        if np.isnan(a) or a <= 0:
            continue
        up = e.kind == "SWEEP_LOW"
        if with_trend and (np.isnan(slow) or (fast > slow) != up):
            continue
        pad = 0.25 * p.stop_atr * a
        tail = " in the direction of the trend" if with_trend else ""
        if up:
            stop, text = float(s.low[i]) - pad, "Price dipped below a recent low and closed back above it"
        else:
            stop, text = float(s.high[i]) + pad, "Price poked above a recent high and closed back below it"
        out.append(Signal(i, Side.LONG if up else Side.SHORT, stop, p.reward, f"{text}{tail}."))
    return out


def sweep_with_trend(ctx: Context, p: Params) -> list[Signal]:
    return _sweep(ctx, p, with_trend=True)


def sweep_any(ctx: Context, p: Params) -> list[Signal]:
    return _sweep(ctx, p, with_trend=False)


def channel_breakout(ctx: Context, p: Params) -> list[Signal]:
    """Yardstick: the plain 20-bar channel breakout."""
    s, v = ctx.s, ctx.v
    out = []
    known = v.atr[1:] > 0
    up, down = known & (s.close[1:] > v.donchian_upper[:-1]), known & (s.close[1:] < v.donchian_lower[:-1])
    for i in (np.flatnonzero(up | down) + 1).tolist():
        a, close = float(v.atr[i]), float(s.close[i])
        if up[i - 1]:
            out.append(Signal(i, Side.LONG, close - p.stop_atr * a, p.reward, "New 20-bar high."))
        else:
            out.append(Signal(i, Side.SHORT, close + p.stop_atr * a, p.reward, "New 20-bar low."))
    return out


def random_entries(ctx: Context, p: Params) -> list[Signal]:
    """Yardstick: coin-flip entries, always the same ones for the same data."""
    rng = np.random.default_rng(20261228)
    draws = rng.random((len(ctx.s), 2))
    out = []
    for i in range(len(ctx.s)):
        a = ctx.v.atr[i]
        if draws[i, 0] > 0.03 or np.isnan(a) or a <= 0:
            continue
        up = draws[i, 1] < 0.5
        close = float(ctx.s.close[i])
        stop = close - p.stop_atr * a if up else close + p.stop_atr * a
        out.append(Signal(i, Side.LONG if up else Side.SHORT, stop, p.reward, "Coin flip."))
    return out


RANGE_BARS = 55
STOP_ATR = 3.0
HALF_AT = 0.5


@dataclass(frozen=True, slots=True)
class Breakout:
    """A close beyond the range of the 55 candles before it, with the scorer's opinion."""

    index: int
    side: Side
    score: float
    numbers: tuple[float, ...]

    @property
    def known(self) -> bool:
        """False when one of the voting candle lengths was not there yet, so the scorer had nothing fair to say."""
        return not math.isnan(self.score)


def range_levels(s: Series, bars: int = RANGE_BARS) -> tuple[F, F]:
    """The highest high and lowest low of the `bars` candles before each candle."""
    high, low = np.full(len(s), np.nan), np.full(len(s), np.nan)
    if len(s) > bars:
        high[bars:] = rolling_max(s.high, bars)[bars - 1 : -1]
        low[bars:] = rolling_min(s.low, bars)[bars - 1 : -1]
    return high, low


def breakouts(ctx: Context) -> list[Breakout]:
    s, atr = ctx.s, ctx.v.atr
    high, low = range_levels(s)
    up = (atr > 0) & (s.close > high)
    i = np.flatnonzero(up | ((atr > 0) & (s.close < low)))
    if not len(i):
        return []
    way = np.where(up[i], 1.0, -1.0)
    a, close, span = atr[i], s.close[i], s.high[i] - s.low[i]
    past = np.where(way > 0, close - high[i], low[i] - close)
    into = np.where(way > 0, close - s.low[i], s.high[i] - close)
    for_it = np.sum([ctx.votes[f][i] * way > 0 for f in ctx.votes] or [np.zeros(len(i))], axis=0).astype(np.float64)
    columns = {
        "vol_rank": score.calm_rank(atr, s.close)[i],
        "break_size": past / a,
        "range_atr": (high[i] - low[i]) / a,
        "body": way * (close - s.open[i]) / a,
        "close_pos": into / (span + 1e-12),
        "cost": score.cost_share(ctx.costs, close, STOP_ATR * a),
        "run": way * (close - s.close[np.maximum(i - score.RUN_BARS, 0)]) / a,
        "N": np.full(len(i), float(RANGE_BARS)),
        "tf": np.full(len(i), ctx.timeframe_ms / 60_000),
        "agree": for_it,
    }
    rows = np.column_stack([columns[name] for name in score.model()["names"]])
    said = np.where(ctx.votes_known[i], score.chance(rows), np.nan).tolist()
    return [
        Breakout(int(k), Side.LONG if w > 0 else Side.SHORT, p, tuple(row))
        for k, w, p, row in zip(i, way, said, rows.tolist(), strict=True)
    ]


def _breakout_signals(ctx: Context, half: float, scored: bool) -> list[Signal]:
    out = []
    for b in breakouts(ctx):
        if scored and not b.score >= score.model()["threshold"]:
            continue
        close, gap = float(ctx.s.close[b.index]), STOP_ATR * float(ctx.v.atr[b.index])
        up = b.side is Side.LONG
        text = f"Price closed {'above' if up else 'below'} its range of {RANGE_BARS} candles."
        out.append(
            Signal(
                b.index, b.side, close - gap if up else close + gap, 0.0, text, STOP_ATR, half, b.score if b.known else None
            )
        )
    return out


def smart_breakout(ctx: Context, _: Params) -> list[Signal]:
    """Its settings were fixed before it was tested, so there is nothing to choose here."""
    return _breakout_signals(ctx, HALF_AT, scored=True)


def any_breakout(ctx: Context, _: Params) -> list[Signal]:
    return _breakout_signals(ctx, HALF_AT, scored=False)


def trend_follow(ctx: Context, _: Params) -> list[Signal]:
    return _breakout_signals(ctx, 0.0, scored=True)


def trend_any(ctx: Context, _: Params) -> list[Signal]:
    return _breakout_signals(ctx, 0.0, scored=False)


def judged(ctx: Context) -> list[tuple[int, int, str, float]]:
    """Every breakout and dip with the two scorers' opinion, worked out once for each chart."""
    if ctx.costs not in ctx.memory:
        ctx.memory[ctx.costs] = high_win.judge(ctx.s, ctx.frames, ctx.costs, ctx.timeframe_ms)
    return ctx.memory[ctx.costs]


def needed(family: str) -> float:
    return high_win.DIP_NEEDS if family == "dip" else high_win.BREAKOUT_NEEDS


def _high_win(ctx: Context, scored: bool) -> list[Signal]:
    """At most one signal a candle: the one the scorers like best."""
    best: dict[int, tuple[float, int, str]] = {}
    for i, way, family, said in judged(ctx):
        if (not scored or said >= needed(family)) and (i not in best or said > best[i][0]):
            best[i] = (said, way, family)
    size, out = ctx.v.atr, []
    for i, (said, way, family) in sorted(best.items()):
        side = "up" if way > 0 else "down"
        dip, broke = f"A short pause in a market that points {side}.", f"Price broke out of its range, {side}wards."
        text = dip if family == "dip" else broke
        stop = float(ctx.s.close[i] - way * high_win.STOP_ATR * size[i])
        out.append(Signal(i, Side.LONG if way > 0 else Side.SHORT, stop, high_win.TARGET, text, score=said))
    return out


def high_win_rate(ctx: Context, _: Params) -> list[Signal]:
    return _high_win(ctx, scored=True)


def high_win_any(ctx: Context, _: Params) -> list[Signal]:
    return _high_win(ctx, scored=False)


@dataclass(frozen=True, slots=True)
class Strategy:
    id: str
    name: str
    idea: str
    signals: SignalFn
    without_filter: SignalFn
    filter_name: str
    timeframes: tuple[str, ...] = ("15m", "1h", "4h")
    scored: bool = False
    choices: tuple[Params, ...] = GRID


BREAKOUT_TIMES = ("1h", "2h", "3h", "4h")
FIXED = (Params(STOP_ATR, 0.0),)
STRATEGIES: dict[str, Strategy] = {
    s.id: s
    for s in (
        Strategy(
            "smart_breakout", "Smart breakout",
            "When price leaves its range and the scorer likes it, follow it. Take half the profit early, "
            "move the stop to the entry, and let the rest run.",
            smart_breakout, any_breakout, "the scorer", BREAKOUT_TIMES, True, FIXED,
        ),
        Strategy(
            "trend_follow", "Trend follow",
            "The same entries, but nothing is sold early: the stop moves along behind price. Fewer wins, bigger ones.",
            trend_follow, trend_any, "the scorer", BREAKOUT_TIMES, True, FIXED,
        ),
        Strategy(
            "high_win_rate", "High win rate",
            "Breakouts and short dips that two scorers like. Everything is sold early, so it wins often, but each win is "
            "only half the size of a loss.",
            high_win_rate, high_win_any, "the scorers", BREAKOUT_TIMES, True, (Params(STOP_ATR, high_win.TARGET),),
        ),
        Strategy(
            "squeeze_breakout", "Squeeze breakout",
            "When price has been unusually quiet, follow the first close outside the Bollinger Bands.",
            squeeze_breakout, band_breakout, "the quiet-spell filter",
        ),
        Strategy(
            "sweep_reversal", "Sweep and return",
            "When price pokes past a recent high or low and closes back, trade the return if it agrees with the trend.",
            sweep_with_trend, sweep_any, "the trend filter",
        ),
    )
}  # fmt: skip
