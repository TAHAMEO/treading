"""Trade-based features: delta, running delta, footprint, large trades, volume profile, VWAP."""

from __future__ import annotations

from collections import deque
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field

import numpy as np

from marketmind.core.types import Bar, Trade

MINUTE = 60_000


@dataclass(slots=True)
class MinuteFlow:
    ts: int
    buy: float = 0.0
    sell: float = 0.0
    levels: dict[float, list[float]] = field(default_factory=dict)


@dataclass(slots=True)
class FlowStore:
    """Per-minute buy and sell volume by price. A break in the data restarts the running delta."""

    bucket: float
    decimals: int
    keep_minutes: int = 720
    minutes: deque[MinuteFlow] = field(default_factory=deque)
    trades: deque[Trade] = field(default_factory=lambda: deque(maxlen=2000))
    started_ts: int | None = None
    last_id: int = -1

    def add(self, t: Trade) -> bool:
        if t.id <= self.last_id or not (t.price > 0 and t.qty > 0):
            return False
        minute = t.ts - t.ts % MINUTE
        if self.minutes and minute < self.minutes[-1].ts:
            minute = self.minutes[-1].ts
        if not self.minutes or minute > self.minutes[-1].ts:
            self.minutes.append(MinuteFlow(minute))
            while len(self.minutes) > self.keep_minutes:
                self.minutes.popleft()
        self.last_id = t.id
        self.started_ts = t.ts if self.started_ts is None else self.started_ts
        flow = self.minutes[-1]
        level = flow.levels.setdefault(round(np.floor(t.price / self.bucket) * self.bucket, self.decimals), [0.0, 0.0])
        if t.buy:
            flow.buy += t.qty
            level[0] += t.qty
        else:
            flow.sell += t.qty
            level[1] += t.qty
        self.trades.append(t)
        return True

    def reset(self) -> None:
        self.minutes.clear()
        self.trades.clear()
        self.started_ts = None

    def bars(self, step_ms: int) -> list[MinuteFlow]:
        out: list[MinuteFlow] = []
        for m in self.minutes:
            ts = m.ts - m.ts % step_ms
            if not out or out[-1].ts != ts:
                out.append(MinuteFlow(ts))
            bar = out[-1]
            bar.buy += m.buy
            bar.sell += m.sell
            for price, (b, s) in m.levels.items():
                level = bar.levels.setdefault(price, [0.0, 0.0])
                level[0] += b
                level[1] += s
        return out

    def running_delta(self) -> list[tuple[int, float]]:
        total, out = 0.0, []
        for m in self.minutes:
            total += m.buy - m.sell
            out.append((m.ts, total))
        return out

    def window(self, since: int) -> tuple[float, float]:
        rows = [m for m in self.minutes if m.ts >= since]
        return sum(m.buy for m in rows), sum(m.sell for m in rows)

    def large_trades(self, share: float = 0.99) -> tuple[float, list[Trade]] | None:
        """Trades in the top 1% of the recent tape. None until there are enough trades to judge."""
        if len(self.trades) < 200:
            return None
        cut = float(np.quantile([t.qty for t in self.trades], share))
        return cut, [t for t in self.trades if t.qty >= cut]


@dataclass(frozen=True, slots=True)
class Profile:
    prices: list[float]
    volumes: list[float]
    poc: float
    value_low: float
    value_high: float


def volume_profile(bars: Sequence[Bar], bins: int = 40) -> Profile | None:
    """Volume by price, spreading each bar's volume evenly over its range. An estimate, not trade-by-trade."""
    rows = [b for b in bars if b.closed and b.volume > 0]
    if len(rows) < 10:
        return None
    low, high = min(b.low for b in rows), max(b.high for b in rows)
    if high <= low:
        return None
    step = (high - low) / bins
    volumes = np.zeros(bins)
    for b in rows:
        first = min(int((b.low - low) / step), bins - 1)
        last = min(int((b.high - low) / step), bins - 1)
        volumes[first : last + 1] += b.volume / (last - first + 1)
    poc = int(volumes.argmax())
    lo = hi = poc
    need = volumes.sum() * 0.7
    while volumes[lo : hi + 1].sum() < need:
        below = volumes[lo - 1] if lo > 0 else -1.0
        above = volumes[hi + 1] if hi < bins - 1 else -1.0
        if above >= below:
            hi += 1
        else:
            lo -= 1
    centres = [low + step * (i + 0.5) for i in range(bins)]
    return Profile(centres, volumes.tolist(), centres[poc], low + step * lo, low + step * (hi + 1))


def session_vwap(bars: Iterable[Bar], day_start: int) -> float | None:
    rows = [b for b in bars if b.closed and b.ts >= day_start]
    total = sum(b.volume for b in rows)
    if total <= 0:
        return None
    return sum((b.high + b.low + b.close) / 3 * b.volume for b in rows) / total
