"""The small parts that the indicators are built from. Every value at candle i uses candles 0..i only."""

from __future__ import annotations

import numpy as np
from numpy.lib.stride_tricks import sliding_window_view
from numpy.typing import NDArray

from marketmind.features.volatility import F, Series, atr, rolling_max, rolling_min

Mask = NDArray[np.bool_]


def before(x: F) -> F:
    return np.concatenate(([np.nan], x[:-1]))


def pick(up: Mask, down: Mask) -> F:
    return np.where(up, 1.0, np.where(down, -1.0, 0.0))


def crossed(a: F, b: F) -> F:
    """The candle on which `a` moves from one side of `b` to the other."""
    side = np.sign(a - b)
    was = before(side)
    return pick((side > 0) & (was <= 0), (side < 0) & (was >= 0))


def new_state(state: F) -> F:
    """The first candle of each new state. A state of 0 is no signal."""
    return np.where(state != before(state), state, 0.0)


def flipped(state: F) -> F:
    was = before(state)
    return pick((state > 0) & (was < 0), (state < 0) & (was > 0))


def wilder(x: F, w: int) -> F:
    """Wilder's average of everything after the first value."""
    out = np.full(len(x), np.nan)
    if len(x) > w:
        value = float(x[1 : w + 1].mean())
        out[w] = value
        for i in range(w + 1, len(x)):
            value += (float(x[i]) - value) / w
            out[i] = value
    return out


def ratio(a: F, b: F) -> F:
    with np.errstate(divide="ignore", invalid="ignore"):
        return np.where(b != 0, a / b, 0.0)


def rsi(close: F, w: int) -> F:
    move = np.diff(close, prepend=close[:1])
    up, down = wilder(np.maximum(move, 0), w), wilder(np.maximum(-move, 0), w)
    return np.where(np.isnan(up), np.nan, np.where(up + down > 0, 100 * ratio(up, up + down), 50.0))


def directional(s: Series, w: int = 14) -> tuple[F, F, F]:
    """ADX with its two direction lines."""
    up, down = np.diff(s.high, prepend=s.high[:1]), -np.diff(s.low, prepend=s.low[:1])
    size = atr(s, w)
    plus = 100 * ratio(wilder(np.where((up > down) & (up > 0), up, 0.0), w), size)
    minus = 100 * ratio(wilder(np.where((down > up) & (down > 0), down, 0.0), w), size)
    gap = np.nan_to_num(100 * ratio(np.abs(plus - minus), plus + minus))
    strength = np.full(len(s), np.nan)
    if len(s) > 2 * w:
        strength[w - 1 :] = wilder(gap[w - 1 :], w)
    return strength, plus, minus


def shift(x: F, by: int) -> F:
    return np.concatenate((np.full(min(by, len(x)), np.nan), x[:-by]))


def channel(s: Series, w: int) -> tuple[F, F]:
    return before(rolling_max(s.high, w)), before(rolling_min(s.low, w))


def cci_line(s: Series) -> F:
    typical = (s.high + s.low + s.close) / 3
    x = np.full(len(s), np.nan)
    if len(s) >= 20:
        win = sliding_window_view(typical, 20)
        for a in range(0, len(win), 20_000):
            part = win[a : a + 20_000]
            mean = part.mean(axis=1)
            spread = np.abs(part - mean[:, None]).mean(axis=1)
            x[19 + a : 19 + a + len(part)] = ratio(part[:, -1] - mean, 0.015 * spread)
    return x
