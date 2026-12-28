"""Order-book sync. The book is only usable while SYNCED; any gap means waiting for a new snapshot."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, field
from enum import StrEnum
from statistics import median

Level = tuple[float, float]


class BookState(StrEnum):
    EMPTY = "EMPTY"
    SYNCED = "SYNCED"
    GAP_DETECTED = "GAP_DETECTED"
    INVALID = "INVALID"


@dataclass(slots=True)
class OrderBook:
    state: BookState = BookState.EMPTY
    seq: int = -1
    ts: int = 0
    gaps: int = 0
    bids: dict[float, float] = field(default_factory=dict)
    asks: dict[float, float] = field(default_factory=dict)

    def _fail(self, state: BookState) -> bool:
        self.state = state
        self.bids.clear()
        self.asks.clear()
        self.gaps += 1
        return False

    @staticmethod
    def _apply(side: dict[float, float], levels: Iterable[Level]) -> bool:
        for price, size in levels:
            if not (0 < price < float("inf")) or not (0 <= size < float("inf")):
                return False
            if size == 0:
                side.pop(price, None)
            else:
                side[price] = size
        return True

    def _healthy(self) -> bool:
        return bool(self.bids) and bool(self.asks) and max(self.bids) < min(self.asks)

    def snapshot(self, seq: int, ts: int, bids: Iterable[Level], asks: Iterable[Level]) -> bool:
        self.bids.clear()
        self.asks.clear()
        ok = self._apply(self.bids, bids) and self._apply(self.asks, asks)
        self.seq, self.ts = seq, ts
        if not ok or not self._healthy():
            return self._fail(BookState.INVALID)
        self.state = BookState.SYNCED
        return True

    def update(self, prev_seq: int, seq: int, ts: int, bids: Iterable[Level], asks: Iterable[Level]) -> bool:
        """Apply a change. Returns False when a new snapshot is needed."""
        if self.state is not BookState.SYNCED:
            return False
        if prev_seq != self.seq:
            return self._fail(BookState.GAP_DETECTED)
        ok = self._apply(self.bids, bids) and self._apply(self.asks, asks)
        self.seq, self.ts = seq, ts
        if not ok or not self._healthy():
            return self._fail(BookState.INVALID)
        return True

    def drop(self) -> None:
        """Connection lost: nothing here can be trusted any more."""
        if self.state is BookState.SYNCED:
            self._fail(BookState.GAP_DETECTED)

    @property
    def usable(self) -> bool:
        return self.state is BookState.SYNCED

    def best(self) -> tuple[float, float] | None:
        return (max(self.bids), min(self.asks)) if self.usable else None

    def top(self, n: int) -> tuple[list[Level], list[Level]] | None:
        if not self.usable:
            return None
        return (
            sorted(self.bids.items(), reverse=True)[:n],
            sorted(self.asks.items())[:n],
        )

    def imbalance(self, n: int = 10) -> float | None:
        """From -1 (all sellers) to +1 (all buyers) across the nearest n levels. None when not synced."""
        top = self.top(n)
        if top is None:
            return None
        b, a = (sum(size for _, size in side) for side in top)
        return (b - a) / (b + a) if b + a > 0 else None


@dataclass(slots=True)
class WallTracker:
    """Displayed orders far larger than their neighbours that stay for a while. Displayed is not a promise."""

    multiple: float = 8.0
    min_age_ms: int = 10_000
    depth: int = 50
    first_seen: dict[tuple[str, float], int] = field(default_factory=dict)

    def observe(self, book: OrderBook, now: int) -> list[dict[str, float | str | int]]:
        top = book.top(self.depth)
        if top is None:
            self.first_seen.clear()
            return []
        seen: dict[tuple[str, float], float] = {}
        for name, side in (("bid", top[0]), ("ask", top[1])):
            if len(side) < 10:
                continue
            typical = median(size for _, size in side)
            for price, size in side:
                if size >= typical * self.multiple:
                    seen[(name, price)] = size
        self.first_seen = {k: self.first_seen.get(k, now) for k in seen}
        return [
            {"side": k[0], "price": k[1], "size": size, "age_ms": now - self.first_seen[k]}
            for k, size in sorted(seen.items(), key=lambda kv: -kv[1])
            if now - self.first_seen[k] >= self.min_age_ms
        ]
