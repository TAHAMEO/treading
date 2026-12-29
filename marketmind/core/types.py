"""Shared types. Times are UTC milliseconds. Money is Decimal; market features are float."""

from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal
from enum import StrEnum
from typing import Any


class Availability(StrEnum):
    """Why a piece of evidence can or cannot be used. Only VERIFIED may ever count."""

    VERIFIED = "VERIFIED"
    COLLECTING = "COLLECTING"
    STALE = "STALE"
    INVALID = "INVALID"
    NOT_CONNECTED = "NOT_CONNECTED"
    NOT_SUPPORTED = "NOT_SUPPORTED_FOR_INSTRUMENT"


class Direction(StrEnum):
    UP = "up"
    DOWN = "down"
    NONE = "none"


class Side(StrEnum):
    LONG = "long"
    SHORT = "short"


class Verdict(StrEnum):
    ELIGIBLE = "ELIGIBLE"
    BLOCKED = "BLOCKED"


TIMEFRAMES: dict[str, int] = {
    "1m": 60_000,
    "5m": 300_000,
    "10m": 600_000,
    "15m": 900_000,
    "30m": 1_800_000,
    "1h": 3_600_000,
    "2h": 7_200_000,
    "3h": 10_800_000,
    "4h": 14_400_000,
    "1d": 86_400_000,
}


@dataclass(frozen=True, slots=True)
class Bar:
    ts: int
    open: float
    high: float
    low: float
    close: float
    volume: float
    closed: bool = True

    def is_valid(self) -> bool:
        body_high = max(self.open, self.close)
        body_low = min(self.open, self.close)
        return 0 < self.low <= body_low and body_high <= self.high < float("inf") and self.volume >= 0


@dataclass(frozen=True, slots=True)
class Trade:
    """One exchange trade. buy=True means the buyer was the aggressor."""

    id: int
    ts: int
    price: float
    qty: float
    buy: bool


@dataclass(frozen=True, slots=True)
class Liquidation:
    """A forced close. long=True means a long position was closed out."""

    ts: int
    price: float
    qty: float
    long: bool


def to_decimal(x: float) -> Decimal:
    """Exact text form. float() first, because numpy numbers print differently."""
    return Decimal(repr(float(x)))


@dataclass(frozen=True, slots=True)
class Setup:
    id: str
    symbol: str
    timeframe: str
    strategy: str
    side: Side
    created_ts: int
    expires_ts: int
    entry: float
    stop: float
    target: float | None
    reason: str
    trail: float = 0.0
    half: float = 0.0
    score: float | None = None


@dataclass(frozen=True, slots=True)
class Quote:
    bid: Decimal
    ask: Decimal
    ts: int

    @property
    def mid(self) -> Decimal:
        return (self.bid + self.ask) / 2

    @property
    def spread(self) -> Decimal:
        return self.ask - self.bid


@dataclass(slots=True)
class Reading:
    """One evidence category at one moment."""

    id: str
    group: str
    name: str
    availability: Availability
    text: str
    direction: Direction = Direction.NONE
    value: float | None = None
    source: str = ""
    as_of: int | None = None
    detail: dict[str, Any] = field(default_factory=dict)
