"""Market structure with exact definitions. Each event carries the time it was confirmed, never earlier.

Swing        a high above the 2 bars before it and not below the 2 bars after it; known 2 bars later.
Break        a close beyond the latest unbroken swing. With the trend: BOS. Against it: CHOCH.
Sweep        a wick beyond the latest swing that closes back inside on the same bar.
Equal levels two swings within 0.1 ATR of each other.
Gap (FVG)    bar 3 does not overlap bar 1, by at least 0.1 ATR; known when bar 3 closes.
Order block  the last opposite candle, within 10 bars, before a break; known when the break closes.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Any

import numpy as np

from marketmind.features.volatility import F, Series

WING = 2
EQUAL_ATR = 0.1
GAP_ATR = 0.1
BLOCK_LOOKBACK = 10
MAX_ZONES = 60


@dataclass(slots=True)
class Event:
    kind: str
    direction: str
    event_ts: int
    confirm_ts: int
    price: float
    low: float | None = None
    high: float | None = None
    ended_ts: int | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(slots=True)
class _Swing:
    price: float
    ts: int
    swept: bool = False


def compute(s: Series, atr: F, timeframe_ms: int) -> tuple[list[Event], F]:
    """Returns events and, for each bar, the trend after that bar (1 up, -1 down, 0 unknown)."""
    events: list[Event] = []
    zones: list[Event] = []
    n = len(s)
    trend_at = np.zeros(n)
    trend = 0
    high: _Swing | None = None
    low: _Swing | None = None
    last_highs: list[float] = []
    last_lows: list[float] = []
    ts, o, h, lo, c = (a.tolist() for a in (s.ts, s.open, s.high, s.low, s.close))
    a = atr.tolist()

    for i in range(n):
        done = ts[i] + timeframe_ms
        size = a[i] if a[i] == a[i] else None

        for zone in zones:
            if zone.ended_ts is None and zone.low is not None and zone.high is not None:
                crossed = lo[i] <= zone.low if zone.direction == "up" else h[i] >= zone.high
                if crossed:
                    zone.ended_ts = done
        zones = [z for z in zones if z.ended_ts is None][-MAX_ZONES:]

        j = i - WING
        if j >= WING:
            before, after = range(j - WING, j), range(j + 1, i + 1)
            if all(h[j] > h[k] for k in before) and all(h[j] >= h[k] for k in after):
                events.append(Event("SWING_HIGH", "none", ts[j], done, h[j]))
                if size and any(abs(h[j] - p) <= EQUAL_ATR * size for p in last_highs):
                    events.append(Event("EQUAL_HIGHS", "none", ts[j], done, h[j]))
                last_highs = [*last_highs, h[j]][-5:]
                high = _Swing(h[j], ts[j])
            if all(lo[j] < lo[k] for k in before) and all(lo[j] <= lo[k] for k in after):
                events.append(Event("SWING_LOW", "none", ts[j], done, lo[j]))
                if size and any(abs(lo[j] - p) <= EQUAL_ATR * size for p in last_lows):
                    events.append(Event("EQUAL_LOWS", "none", ts[j], done, lo[j]))
                last_lows = [*last_lows, lo[j]][-5:]
                low = _Swing(lo[j], ts[j])

        if high and h[i] > high.price:
            if c[i] > high.price:
                events.append(Event("CHOCH" if trend < 0 else "BOS", "up", high.ts, done, high.price))
                trend = 1
                high = None
                block = _order_block(i, "up", ts, o, h, lo, c, done)
                if block:
                    events.append(block)
                    zones.append(block)
            elif not high.swept:
                high.swept = True
                events.append(Event("SWEEP_HIGH", "down", ts[i], done, high.price, high=h[i]))
        if low and lo[i] < low.price:
            if c[i] < low.price:
                events.append(Event("CHOCH" if trend > 0 else "BOS", "down", low.ts, done, low.price))
                trend = -1
                low = None
                block = _order_block(i, "down", ts, o, h, lo, c, done)
                if block:
                    events.append(block)
                    zones.append(block)
            elif not low.swept:
                low.swept = True
                events.append(Event("SWEEP_LOW", "up", ts[i], done, low.price, low=lo[i]))

        if i >= 2 and size:
            if lo[i] - h[i - 2] >= GAP_ATR * size:
                gap = Event("FVG", "up", ts[i - 1], done, h[i - 2], low=h[i - 2], high=lo[i])
                events.append(gap)
                zones.append(gap)
            elif lo[i - 2] - h[i] >= GAP_ATR * size:
                gap = Event("FVG", "down", ts[i - 1], done, lo[i - 2], low=h[i], high=lo[i - 2])
                events.append(gap)
                zones.append(gap)
        trend_at[i] = trend
    return events, trend_at


def _order_block(
    i: int,
    direction: str,
    ts: list[int],
    o: list[float],
    h: list[float],
    lo: list[float],
    c: list[float],
    done: int,
) -> Event | None:
    for m in range(i - 1, max(-1, i - 1 - BLOCK_LOOKBACK), -1):
        if (c[m] < o[m]) if direction == "up" else (c[m] > o[m]):
            return Event("ORDER_BLOCK", direction, ts[m], done, c[m], low=lo[m], high=h[m])
    return None
