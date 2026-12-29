"""Expected daily range: how far price may travel from the day's high to its low. It says nothing about direction.

Before the day starts, a HAR model (yesterday, last week, last month) makes the first guess. During the day the guess is
corrected with how far price has already travelled, using what earlier days did from the same hour onwards.
Its own past forecasts are scored against the better of two simple guesses: the same range as yesterday, or the average of
the same weekday over the last four weeks. Both simple guesses also know how far price has already travelled.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import asdict, dataclass
from typing import Any

import numpy as np

from marketmind.core.types import Bar
from marketmind.features.volatility import F

DAY = 86_400_000
BARS_PER_DAY = 96
BAR = DAY // BARS_PER_DAY
WARMUP = 120
MONTH = 22
MIN_MISSES = 30


@dataclass(frozen=True, slots=True)
class RangeForecast:
    for_day: int
    typical_pct: float
    wide_pct: float
    scored_days: int
    error: float
    naive_error: float
    inside_wide: float
    so_far_pct: float
    bars_seen: int

    @property
    def better_than_naive(self) -> bool:
        return self.error < self.naive_error

    def to_dict(self) -> dict[str, Any]:
        return {**asdict(self), "better_than_naive": self.better_than_naive}


@dataclass(frozen=True, slots=True)
class Days:
    """Full UTC days only. Everything is a logarithm of a share of price."""

    start: list[int]
    vol: F
    span: F
    travelled: F
    """One row per day: the range after each 15-minute candle."""


def daily(bars: Sequence[Bar]) -> Days:
    groups: dict[int, list[Bar]] = {}
    for b in bars:
        if b.closed:
            groups.setdefault(b.ts // DAY, []).append(b)
    start, vol, travelled = [], [], []
    for day, rows in sorted(groups.items()):
        if len(rows) != BARS_PER_DAY:
            continue
        high, low = np.array([b.high for b in rows]), np.array([b.low for b in rows])
        # Parkinson's estimate: highs and lows say more about volatility than closing prices alone.
        variance = float((np.log(high / low) ** 2).sum()) / (4 * np.log(2))
        reach = (np.maximum.accumulate(high) - np.minimum.accumulate(low)) / rows[0].open
        if variance <= 0 or reach[-1] <= 0:
            continue
        start.append(day * DAY)
        vol.append(0.5 * np.log(variance))
        travelled.append(np.log(np.maximum(reach, 1e-6)))
    table = np.array(travelled).reshape(-1, BARS_PER_DAY)
    return Days(start, np.array(vol), table[:, -1], table)


def _features(vol: F, at: int, day: int) -> F:
    """Known before the day starts. Weekends are flagged because gold barely moves while its main market is shut."""
    weekday = (day // DAY + 3) % 7
    flags = [float(weekday == d) for d in (5, 6, 0)]
    return np.array([1.0, vol[at - 1], vol[at - 5 : at].mean(), vol[at - MONTH : at].mean(), *flags])


def _rms(x: Sequence[float] | F) -> float:
    return float(np.sqrt(np.mean(np.square(x))))


class RangeModel:
    """Fitted once a day. `update` then corrects today's guess as the day goes on."""

    def __init__(self, days: Days) -> None:
        n = len(days.start)
        if n < WARMUP + MIN_MISSES:
            raise ValueError("not enough history")
        self.for_day = days.start[-1] + DAY
        x = np.array([_features(days.vol, t, days.start[t] if t < n else self.for_day) for t in range(MONTH, n + 1)])
        y = days.span[MONTH:]
        first = WARMUP - MONTH
        # Each past day is guessed with a model fitted only on the days before it.
        self.guess = np.array([x[t] @ np.linalg.lstsq(x[:t], y[:t], rcond=None)[0] for t in range(first, len(y) + 1)])
        self.actual = y[first:]
        self.travelled = days.travelled[WARMUP:]
        weekly = (days.span[WARMUP - 7 : n - 7] + days.span[WARMUP - 14 : n - 14]) / 4
        weekly = weekly + (days.span[WARMUP - 21 : n - 21] + days.span[WARMUP - 28 : n - 28]) / 4
        self.simple = (days.span[WARMUP - 1 : n - 1], weekly)

    def update(self, today: Sequence[Bar]) -> RangeForecast:
        """`today` holds the day's closed 15-minute candles so far, or nothing."""
        rows = [b for b in today if b.closed and self.for_day <= b.ts < self.for_day + DAY]
        seen = min(len(rows), BARS_PER_DAY - 1)
        # A missing candle could hide a high or low, so then the first guess of the day stands.
        if not rows or rows[-1].ts != self.for_day + (len(rows) - 1) * BAR:
            return self._result(0, 0.0, self.guess, self.actual, self.simple)
        reach = max((max(b.high for b in rows) - min(b.low for b in rows)) / rows[0].open, 1e-6)
        past = self.travelled[:, seen - 1]
        so_far = np.append(past, np.log(reach))
        x = np.column_stack([np.ones(len(so_far)), self.guess, so_far])
        left = self.actual - past
        guess = np.full(len(so_far), np.nan)
        for t in range(MIN_MISSES, len(so_far)):
            guess[t] = so_far[t] + max(0.0, float(x[t] @ np.linalg.lstsq(x[:t], left[:t], rcond=None)[0]))
        k = MIN_MISSES
        simple = tuple(np.maximum(s, past)[k:] for s in self.simple)
        return self._result(seen, reach, guess[k:], self.actual[k:], simple)

    def _result(self, seen: int, reach: float, guess: F, actual: F, simple: tuple[F, ...]) -> RangeForecast:
        misses = actual - guess[:-1]
        inside = [misses[t] <= np.quantile(misses[:t], 0.8) for t in range(MIN_MISSES, len(misses))]
        middle, wide = (float(np.exp(guess[-1] + np.quantile(misses, q))) for q in (0.5, 0.8))
        return RangeForecast(
            for_day=self.for_day,
            typical_pct=max(middle, reach) * 100,
            wide_pct=max(wide, reach) * 100,
            scored_days=len(misses),
            error=_rms(misses),
            naive_error=min(_rms(actual - s) for s in simple),
            inside_wide=float(np.mean(inside)) if inside else float("nan"),
            so_far_pct=reach * 100,
            bars_seen=seen,
        )


def fit(bars: Sequence[Bar]) -> RangeModel | None:
    days = daily(bars)
    return RangeModel(days) if len(days.start) >= WARMUP + MIN_MISSES else None
