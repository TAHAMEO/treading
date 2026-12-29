"""The trading ideas under test, their unfiltered versions, and simple yardsticks.

Live setups and backtests call the same functions, so what is tested is what is shown.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

import numpy as np

from marketmind.core.types import Side
from marketmind.features.structure import Event
from marketmind.features.volatility import SQUEEZE_RANK, F, Series, Volatility, rolling_max, rolling_min


@dataclass(frozen=True, slots=True)
class Signal:
    index: int
    side: Side
    stop: float
    reward: float
    reason: str
    trail: float = 0.0
    """Above zero: no target and no time limit. The stop follows the best close, this many ATR behind it."""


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


TREND_BARS = 120
TREND_ATR = 3.0


def trend_levels(s: Series, bars: int = TREND_BARS) -> tuple[F, F]:
    """The highest high and lowest low of the `bars` candles before each candle."""
    high, low = np.full(len(s), np.nan), np.full(len(s), np.nan)
    if len(s) > bars:
        high[bars:] = rolling_max(s.high, bars)[bars - 1 : -1]
        low[bars:] = rolling_min(s.low, bars)[bars - 1 : -1]
    return high, low


def _trend(ctx: Context, reward: float, trail: float) -> list[Signal]:
    s, atr = ctx.s, ctx.v.atr
    high, low = trend_levels(s)
    up, down = (atr > 0) & (s.close > high), (atr > 0) & (s.close < low)
    out = []
    for i in np.flatnonzero(up | down).tolist():
        close, gap = float(s.close[i]), TREND_ATR * float(atr[i])
        if up[i]:
            out.append(Signal(i, Side.LONG, close - gap, reward, "Price closed above its 20-day high.", trail))
        else:
            out.append(Signal(i, Side.SHORT, close + gap, reward, "Price closed below its 20-day low.", trail))
    return out


def trend_follow(ctx: Context, _: Params) -> list[Signal]:
    """Its settings were fixed before it was tested, so there is nothing to choose here."""
    return _trend(ctx, 0.0, TREND_ATR)


def trend_fixed_target(ctx: Context, p: Params) -> list[Signal]:
    return _trend(ctx, p.reward, 0.0)


@dataclass(frozen=True, slots=True)
class Strategy:
    id: str
    name: str
    idea: str
    signals: SignalFn
    without_filter: SignalFn
    filter_name: str
    timeframes: tuple[str, ...] = ("15m", "1h", "4h")
    choices: tuple[Params, ...] = GRID


STRATEGIES: dict[str, Strategy] = {
    s.id: s
    for s in (
        Strategy(
            "trend_follow", "Trend follow",
            "When price closes beyond its 20-day high or low, follow it. No target: the stop moves along behind price.",
            trend_follow, trend_fixed_target, "the moving stop", ("4h",), (Params(TREND_ATR, 0.0),),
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
