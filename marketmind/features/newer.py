"""Twenty newer indicators that traders share on charting sites, written from their published rules.

A signal at candle i uses candles 0..i only, also where the original redraws the past.
"""

from __future__ import annotations

import numpy as np
from numpy.lib.stride_tricks import sliding_window_view

from marketmind.features.basics import (
    before,
    cci_line,
    crossed,
    directional,
    flipped,
    new_state,
    pick,
    ratio,
    rsi,
    shift,
    wilder,
)  # fmt: skip
from marketmind.features.volatility import F, Series, atr, ema, rolling_max, rolling_min, rolling_std, sma

HOUR, DAY = 3_600_000, 86_400_000
MONDAY = 4 * DAY
"""1970 began on a Thursday, so the first Monday is four days in."""


def _weighted(x: F, weights: F) -> F:
    """A moving sum with fixed weights, the last one for the newest value."""
    out = np.full(len(x), np.nan)
    if len(x) >= len(weights):
        out[len(weights) - 1 :] = np.convolve(x, weights[::-1], "valid")
    return out


def wma(x: F, w: int) -> F:
    weights = np.arange(1.0, w + 1)
    return _weighted(x, weights / weights.sum())


def _true_range(s: Series) -> F:
    was = np.concatenate((s.close[:1], s.close[:-1]))
    reach = np.maximum(s.high - s.low, np.maximum(np.abs(s.high - was), np.abs(s.low - was)))
    return np.asarray(reach, dtype=np.float64)


def _later(fn_start: int, part: F, size: int) -> F:
    """Puts a line that was worked out from candle `fn_start` on back in its place."""
    out = np.full(size, np.nan)
    out[fn_start:] = part
    return out


def _ema_from(x: F, start: int, w: int) -> F:
    return _later(start, ema(x[start:], w), len(x)) if len(x) > start else np.full(len(x), np.nan)


def _candle_ms(s: Series) -> int:
    return int(np.diff(s.ts[:200]).min()) if len(s) > 1 else HOUR


# --- trend -----------------------------------------------------------------------------------------------------------
def hull(s: Series, w: int = 55) -> F:
    quick = 2 * wma(s.close, w // 2) - wma(s.close, w)
    return _later(w - 1, wma(quick[w - 1 :], int(w**0.5)), len(s)) if len(s) >= w else quick


def hull_turn(s: Series) -> F:
    line = hull(s)
    return flipped(np.sign(line - shift(line, 2)))


def kama(s: Series, w: int = 10, quick: int = 2, slow: int = 30) -> F:
    """Kaufman's average: fast when price goes somewhere, slow when it only shakes."""
    close, out = s.close, np.full(len(s), np.nan)
    if len(s) <= w:
        return out
    step = np.abs(np.diff(close, prepend=close[:1]))
    path = np.concatenate(([0.0], np.cumsum(step)))
    way = ratio(np.abs(close[w:] - close[:-w]), path[w + 1 :] - path[1:-w])
    pull = ((way * (2 / (quick + 1) - 2 / (slow + 1)) + 2 / (slow + 1)) ** 2).tolist()
    value, prices = float(close[: w + 1].mean()), close.tolist()
    for i in range(w, len(prices)):
        value += pull[i - w] * (prices[i] - value)
        out[i] = value
    return out


def kama_cross(s: Series) -> F:
    return crossed(s.close, kama(s))


def half_trend(s: Series, reach: int = 2) -> tuple[F, F]:
    """Which way it points, and its line, which only moves in the direction of the trend."""
    way, line = np.zeros(len(s)), np.full(len(s), np.nan)
    if len(s) <= reach:
        return way, line
    top, bottom = rolling_max(s.high, reach).tolist(), rolling_min(s.low, reach).tolist()
    mean_high, mean_low = sma(s.high, reach).tolist(), sma(s.low, reach).tolist()
    high, low, close = s.high.tolist(), s.low.tolist(), s.close.tolist()
    trend, ceiling, floor = 1, bottom[reach - 1], top[reach - 1]
    for i in range(reach, len(close)):
        if trend > 0:
            ceiling = max(ceiling, bottom[i])
            if mean_high[i] < ceiling and close[i] < low[i - 1]:
                trend, floor = -1, top[i]
        else:
            floor = min(floor, top[i])
            if mean_low[i] > floor and close[i] > high[i - 1]:
                trend, ceiling = 1, bottom[i]
        way[i], line[i] = trend, ceiling if trend > 0 else floor
    return way, line


def _trail(close: F, reach: F) -> tuple[F, F]:
    """A stop that follows price at a given distance and jumps to the other side when price closes through it."""
    way, line = np.zeros(len(close)), np.full(len(close), np.nan)
    known = np.flatnonzero(~np.isnan(reach))
    if not len(known):
        return way, line
    price, gap, start = close.tolist(), reach.tolist(), int(known[0])
    stop, trend = price[start] - gap[start], 1
    for i in range(start, len(price)):
        if i > start:
            p, q = price[i], price[i - 1]
            if p > stop and q > stop:
                stop = max(stop, p - gap[i])
            elif p < stop and q < stop:
                stop = min(stop, p + gap[i])
            else:
                stop = p - gap[i] if p > stop else p + gap[i]
            trend = 1 if p > stop else -1
        way[i], line[i] = trend, stop
    return way, line


def ut_bot(s: Series) -> tuple[F, F]:
    return _trail(s.close, atr(s, 10))


def chandelier(s: Series, w: int = 22, width: float = 3.0) -> tuple[F, F]:
    size = atr(s, w)
    under, over = rolling_max(s.high, w) - width * size, rolling_min(s.low, w) + width * size
    way, line = np.zeros(len(s)), np.full(len(s), np.nan)
    close, a, b = s.close.tolist(), under.tolist(), over.tolist()
    trend = 1
    for i in range(w, len(close)):
        if close[i - 1] > a[i - 1]:
            a[i] = max(a[i], a[i - 1])
        if close[i - 1] < b[i - 1]:
            b[i] = min(b[i], b[i - 1])
        trend = 1 if close[i] > b[i - 1] else -1 if close[i] < a[i - 1] else trend
        way[i], line[i] = trend, a[i] if trend > 0 else b[i]
    return way, line


def _hold(state: F) -> F:
    """Keeps the last side until the other side appears."""
    at = np.maximum.accumulate(np.where(state != 0, np.arange(len(state)), 0))
    return np.asarray(state[at], dtype=np.float64)


def ssl(s: Series, w: int = 10) -> tuple[F, F, F]:
    high, low = sma(s.high, w), sma(s.low, w)
    side = _hold(pick(s.close > high, s.close < low))
    return side, np.where(side < 0, low, high), np.where(side < 0, high, low)


def vortex(s: Series, w: int = 14) -> tuple[F, F]:
    size = _true_range(s)[1:]
    up, down = np.abs(s.high[1:] - s.low[:-1]), np.abs(s.low[1:] - s.high[:-1])
    if len(s) <= w:
        return np.full(len(s), np.nan), np.full(len(s), np.nan)
    total = sma(size, w)
    return _later(1, ratio(sma(up, w), total), len(s)), _later(1, ratio(sma(down, w), total), len(s))


def range_filter(s: Series, w: int = 100, width: float = 3.0) -> tuple[F, F]:
    way, line = np.zeros(len(s)), np.full(len(s), np.nan)
    move = np.abs(np.diff(s.close, prepend=s.close[:1]))
    gap = width * _ema_from(_ema_from(move, 1, w), w, 2 * w - 1)
    known = np.flatnonzero(~np.isnan(gap))
    if not len(known):
        return way, line
    price, reach, start = s.close.tolist(), gap.tolist(), int(known[0])
    value, trend = price[start], 0
    for i in range(start, len(price)):
        was = value
        value = max(value, price[i] - reach[i]) if price[i] > value else min(value, price[i] + reach[i])
        trend = 1 if value > was else -1 if value < was else trend
        way[i], line[i] = trend, value
    return way, line


def alligator(s: Series) -> tuple[F, F, F]:
    middle = (s.high + s.low) / 2

    def jaw(w: int, ahead: int) -> F:
        first = np.concatenate((middle[:1], middle))
        return shift(wilder(first, w)[1:], ahead)

    return jaw(13, 8), jaw(8, 5), jaw(5, 3)


def alligator_open(s: Series) -> F:
    slow, middle, quick = alligator(s)
    return new_state(pick((quick > middle) & (middle > slow), (quick < middle) & (middle < slow)))


# --- turning points --------------------------------------------------------------------------------------------------
def wave_trend(s: Series) -> tuple[F, F]:
    typical = (s.high + s.low + s.close) / 3
    middle = ema(typical, 10)
    spread = _ema_from(np.abs(typical - middle), 9, 10)
    line = _ema_from(ratio(typical - middle, 0.015 * spread), 18, 21)
    return line, _later(38, sma(line[38:], 4), len(s)) if len(s) > 38 else np.full(len(s), np.nan)


def wave_turn(s: Series) -> F:
    line, slow = wave_trend(s)
    turn = crossed(line, slow)
    return pick((turn > 0) & (slow < -53), (turn < 0) & (slow > 53))


def qqe(s: Series, width: float = 4.236) -> tuple[F, F]:
    """A smoothed RSI and the stop that follows it."""
    line = _ema_from(rsi(s.close, 14), 14, 5)
    move = np.abs(np.diff(line, prepend=np.nan))
    gap = width * _ema_from(_ema_from(move, 19, 27), 45, 27)
    way, stop = _trail(line, gap)
    return line, np.where(way == 0, np.nan, stop)


def connors(s: Series) -> F:
    """The average of a quick RSI, the RSI of the winning or losing run, and how unusual the last move was."""
    move = np.diff(s.close, prepend=s.close[:1])
    run, runs = 0, []
    for m in np.sign(move).tolist():
        run = 0 if m == 0 else run + int(m) if run * m > 0 else int(m)
        runs.append(float(run))
    last = np.full(len(s), np.nan)
    change = ratio(move, s.close - move)
    if len(s) > 101:
        win = sliding_window_view(change[1:], 101)
        for a in range(0, len(win), 20_000):
            part = win[a : a + 20_000]
            last[101 + a : 101 + a + len(part)] = (part[:, :-1] < part[:, -1:]).mean(axis=1) * 100
    return np.asarray((rsi(s.close, 3) + rsi(np.array(runs), 2) + last) / 3, dtype=np.float64)


def connors_turn(s: Series) -> F:
    x = connors(s)
    was = before(x)
    return pick((x < 10) & (was >= 10), (x > 90) & (was <= 90))


def fisher(s: Series, w: int = 9) -> tuple[F, F]:
    middle = (s.high + s.low) / 2
    top, bottom = rolling_max(middle, w), rolling_min(middle, w)
    place = np.where(np.isnan(top), np.nan, 2 * ratio(middle - bottom, np.maximum(top - bottom, 0.001)) - 1)
    out = np.full(len(s), np.nan)
    value = line = 0.0
    for i, p in enumerate(place.tolist()):
        if np.isnan(p):
            continue
        value = 0.33 * p + 0.67 * value
        value = 0.999 if value > 0.99 else -0.999 if value < -0.99 else value
        line = 0.5 * float(np.log((1 + value) / (1 - value))) + 0.5 * line
        out[i] = line
    return out, before(out)


# --- breakouts and price shapes --------------------------------------------------------------------------------------
def squeeze_momentum(s: Series, w: int = 20) -> tuple[F, F]:
    """The push behind price, and 1 while the Bollinger Bands sit inside the Keltner bands."""
    middle = sma(s.close, w)
    quiet = 2 * rolling_std(s.close, w) < 1.5 * sma(_true_range(s), w)
    base = ((rolling_max(s.high, w) + rolling_min(s.low, w)) / 2 + middle) / 2
    # The newest point of a straight line fitted through the last w values.
    k = np.arange(w) - (w - 1) / 2
    line = 1 / w + k * (w - 1) / 2 / (k**2).sum()
    gap = s.close - base
    push = _later(w - 1, _weighted(gap[w - 1 :], line), len(s)) if len(s) >= w else gap
    return push, np.where(quiet, 1.0, 0.0)


def squeeze_release(s: Series) -> F:
    push, quiet = squeeze_momentum(s)
    freed = (before(quiet) == 1) & (quiet == 0)
    return pick(freed & (push > 0), freed & (push < 0))


def narrow_break(s: Series) -> F:
    """The candle before was the narrowest of seven, and this one closed beyond it."""
    size = s.high - s.low
    small = before(np.where(size <= rolling_min(size, 7), 1.0, 0.0)) == 1
    return pick(small & (s.close > before(s.high)), small & (s.close < before(s.low)))


def _swing(x: F, w: int = 5) -> F:
    """The newest high that stood above w candles on each side, from the candle on which that was certain."""
    out = np.full(len(x), np.nan)
    size = 2 * w + 1
    if len(x) >= size:
        win = sliding_window_view(x, size)
        peak = win[:, w]
        sure = (peak >= win.max(axis=1)) & (peak > win[:, :w].max(axis=1))
        at = np.maximum.accumulate(np.where(sure, np.arange(len(win)), -1))
        out[size - 1 :] = np.where(at >= 0, peak[np.maximum(at, 0)], np.nan)
    return out


def structure_lines(s: Series) -> tuple[F, F]:
    return _swing(s.high), -_swing(-s.low)


def structure_break(s: Series) -> F:
    high, low = structure_lines(s)
    up, down = before(s.close), before(s.close)
    return pick((s.close > high) & (up <= high), (s.close < low) & (down >= low))


def price_gaps(s: Series) -> tuple[F, F]:
    """The newest gap between a candle and the one two before it: where buyers, and sellers, left a hole."""
    size = atr(s)
    lift, drop = s.low - shift(s.high, 2), shift(s.low, 2) - s.high
    index = np.arange(len(s))
    out = []
    for hole, edge in ((lift, s.low), (drop, s.high)):
        at = np.maximum.accumulate(np.where(hole > 0.25 * size, index, -1))
        out.append(np.where(at >= 0, edge[np.maximum(at, 0)], np.nan))
    return out[0], out[1]


def gap_return(s: Series) -> F:
    """Price came back to the newest gap for the first time and closed away from it again."""
    under, over = price_gaps(s)
    was_under, was_over = before(under), before(over)
    found = pick((s.low <= was_under) & (s.close > was_under), (s.high >= was_over) & (s.close < was_over))
    out, used = np.zeros(len(s)), {1.0: np.nan, -1.0: np.nan}
    for i in np.flatnonzero(found).tolist():
        side = float(found[i])
        edge = float((was_under if side > 0 else was_over)[i])
        if edge != used[side]:
            used[side], out[i] = edge, side
    return out


def _period(s: Series, long_from: int) -> F:
    """Number of the day each candle belongs to, or of the week for long candles."""
    if _candle_ms(s) >= long_from:
        return ((s.ts - MONDAY) // (7 * DAY)).astype(np.float64)
    return (s.ts // DAY).astype(np.float64)


def fair_price(s: Series) -> F:
    """The average price paid since the day began (since Monday for candles of two hours and more)."""
    if not len(s):
        return s.close
    period = _period(s, 2 * HOUR)
    start = np.maximum.accumulate(np.where(period != before(period), np.arange(len(s)), 0))
    size = np.where(s.volume > 0, s.volume, 1e-9)
    paid = np.concatenate(([0.0], np.cumsum((s.high + s.low + s.close) / 3 * size)))
    amount = np.concatenate(([0.0], np.cumsum(size)))
    return np.asarray((paid[1:] - paid[start]) / (amount[1:] - amount[start]), dtype=np.float64)


def fair_cross(s: Series) -> F:
    # Rounded, so a price that equals the average is not pushed to one side by noise in the last digit.
    return crossed(s.close, np.round(fair_price(s), 8))


def day_before(s: Series) -> tuple[F, F]:
    """High and low of the day before (of the week before for daily candles)."""
    if not len(s):
        return s.high, s.low
    period = _period(s, DAY)
    starts = np.flatnonzero(period != before(period))
    high, low = np.maximum.reduceat(s.high, starts), np.minimum.reduceat(s.low, starts)
    which = np.searchsorted(starts, np.arange(len(s)), side="right") - 1
    return before(high)[which], before(low)[which]


def day_break(s: Series) -> F:
    high, low = day_before(s)
    state = pick(s.close > high, s.close < low)
    period = _period(s, DAY)
    return np.where((state != before(state)) | (period != before(period)), state, 0.0)


NEAR, AHEAD, MEMORY = 8, 4, 2000


def look_alikes(s: Series) -> F:
    """Finds the eight past moments most like this one: how many rose in the next four candles, minus those that fell.

    The distance is the Lorentzian one: one wild number cannot outweigh the others."""
    wave, _ = wave_trend(s)
    rows = np.column_stack([rsi(s.close, 14), wave, cci_line(s), directional(s, 20)[0], rsi(s.close, 9)])
    out = np.full(len(s), np.nan)
    first = int(np.flatnonzero(~np.isnan(rows).any(axis=1))[0]) if (~np.isnan(rows).any(axis=1)).any() else len(s)
    later = np.full(len(s), np.nan)
    if len(s) > AHEAD:
        later[:-AHEAD] = np.sign(s.close[AHEAD:] - s.close[:-AHEAD])
    # Every fourth candle only, as in the original, so neighbours are not the same moment twice.
    shelf = np.arange(first, len(s) - AHEAD, AHEAD)
    part = 2000
    for a in range(first + 200, len(s), part):
        now = np.arange(a, min(a + part, len(s)))
        pool = shelf[(shelf >= now[0] - MEMORY - part) & (shelf + AHEAD <= now[-1])]
        gap = np.zeros((len(now), len(pool)), dtype=np.float32)
        for c in range(rows.shape[1]):
            x = rows[:, c].astype(np.float32)
            gap += np.log1p(np.abs(x[now][:, None] - x[pool][None, :]))
        # Only moments whose next four candles are over, and not older than the memory.
        gap[(pool[None, :] + AHEAD > now[:, None]) | (pool[None, :] < now[:, None] - MEMORY)] = np.inf
        best = np.argpartition(gap, NEAR, axis=1)[:, :NEAR]
        out[now] = later[pool[best]].sum(axis=1)
    return out


def look_alike_turn(s: Series) -> F:
    return flipped(_hold(np.nan_to_num(np.sign(look_alikes(s)))))
