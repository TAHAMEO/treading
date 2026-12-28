"""Volatility features. Every value at bar i uses bars 0..i only. Unknown values are NaN, never zero."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

import numpy as np
from numpy.lib.stride_tricks import sliding_window_view
from numpy.typing import NDArray

from marketmind.core.types import Bar

F = NDArray[np.float64]


@dataclass(frozen=True, slots=True)
class Series:
    ts: NDArray[np.int64]
    open: F
    high: F
    low: F
    close: F
    volume: F

    def __len__(self) -> int:
        return len(self.ts)

    def cut(self, n: int) -> Series:
        return Series(self.ts[:n], self.open[:n], self.high[:n], self.low[:n], self.close[:n], self.volume[:n])


def to_series(bars: Sequence[Bar]) -> Series:
    """Closed bars only. A forming bar never reaches a feature."""
    closed = [b for b in bars if b.closed]
    cols = np.array([(b.open, b.high, b.low, b.close, b.volume) for b in closed], dtype=np.float64).reshape(-1, 5)
    return Series(np.array([b.ts for b in closed], dtype=np.int64), *(cols[:, i] for i in range(5)))


def _pad(values: F, n: int) -> F:
    out = np.full(n, np.nan)
    if len(values):
        out[n - len(values) :] = values
    return out


def sma(x: F, w: int) -> F:
    return _pad(sliding_window_view(x, w).mean(axis=1), len(x)) if len(x) >= w else np.full(len(x), np.nan)


def rolling_std(x: F, w: int) -> F:
    return _pad(sliding_window_view(x, w).std(axis=1), len(x)) if len(x) >= w else np.full(len(x), np.nan)


def rolling_max(x: F, w: int) -> F:
    return _pad(sliding_window_view(x, w).max(axis=1), len(x)) if len(x) >= w else np.full(len(x), np.nan)


def rolling_min(x: F, w: int) -> F:
    return _pad(sliding_window_view(x, w).min(axis=1), len(x)) if len(x) >= w else np.full(len(x), np.nan)


def _smooth(x: F, w: int, alpha: float) -> F:
    """Recursive average seeded with the plain mean of the first w values."""
    out = np.full(len(x), np.nan)
    if len(x) < w:
        return out
    value = float(x[:w].mean())
    out[w - 1] = value
    for i in range(w, len(x)):
        value += alpha * (float(x[i]) - value)
        out[i] = value
    return out


def ema(x: F, w: int) -> F:
    return _smooth(x, w, 2 / (w + 1))


def atr(s: Series, w: int = 14) -> F:
    """Wilder average true range."""
    if len(s) == 0:
        return np.array([], dtype=np.float64)
    prev = np.concatenate(([s.close[0]], s.close[:-1]))
    true_range = np.maximum(s.high - s.low, np.maximum(np.abs(s.high - prev), np.abs(s.low - prev)))
    return _smooth(true_range, w, 1 / w)


def rank(x: F, w: int) -> F:
    """Share of the last w values (this one included) that are at or below this one."""
    out = np.full(len(x), np.nan)
    if len(x) < w:
        return out
    win = sliding_window_view(x, w)
    known = ~np.isnan(win).any(axis=1)
    shares = (win <= win[:, -1:]).mean(axis=1)
    out[w - 1 :] = np.where(known, shares, np.nan)
    return out


@dataclass(frozen=True, slots=True)
class Volatility:
    middle: F
    upper: F
    lower: F
    percent_b: F
    bandwidth: F
    bandwidth_rank: F
    atr: F
    atr_rank: F
    keltner_upper: F
    keltner_lower: F
    donchian_upper: F
    donchian_lower: F
    ema_fast: F
    ema_slow: F


SQUEEZE_RANK = 0.20


def compute(s: Series, window: int = 20, width: float = 2.0, lookback: int = 120) -> Volatility:
    middle = sma(s.close, window)
    dev = rolling_std(s.close, window)
    upper, lower = middle + width * dev, middle - width * dev
    span = upper - lower
    with np.errstate(divide="ignore", invalid="ignore"):
        percent_b = np.where(span > 0, (s.close - lower) / span, np.nan)
        bandwidth = np.where(middle > 0, span / middle, np.nan)
    true_range = atr(s)
    base = ema(s.close, window)
    return Volatility(
        middle, upper, lower, percent_b, bandwidth, rank(bandwidth, lookback),
        true_range, rank(true_range, lookback),
        base + 1.5 * true_range, base - 1.5 * true_range,
        rolling_max(s.high, window), rolling_min(s.low, window),
        base, ema(s.close, 50),
    )  # fmt: skip


def band_state(s: Series, v: Volatility) -> str:
    """One word for what the bands are doing at the last closed bar."""
    n = len(s)
    if n == 0 or np.isnan(v.bandwidth_rank[-1]):
        return "UNKNOWN"
    recent = v.bandwidth_rank[max(0, n - 6) : n - 1]
    was_squeezed = bool(np.any(recent <= SQUEEZE_RANK))
    b = v.percent_b[-1]
    if was_squeezed and (b > 1 or b < 0):
        return "RELEASE_UP" if b > 1 else "RELEASE_DOWN"
    if v.bandwidth_rank[-1] <= SQUEEZE_RANK:
        return "SQUEEZE"
    last3 = v.percent_b[-3:]
    if np.all(last3 > 0.8):
        return "WALKING_UP"
    if np.all(last3 < 0.2):
        return "WALKING_DOWN"
    if v.bandwidth_rank[-1] >= 0.8:
        return "WIDE"
    return "NORMAL"
