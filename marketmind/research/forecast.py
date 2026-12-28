"""Expected daily range. A HAR model (yesterday, last week, last month) forecasts how far price may travel.

It says nothing about direction. Its own past forecasts are scored against the better of two simple guesses:
the same range as yesterday, or the average of the same weekday over the last four weeks.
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
WARMUP = 120


@dataclass(frozen=True, slots=True)
class RangeForecast:
    for_day: int
    typical_pct: float
    wide_pct: float
    scored_days: int
    error: float
    naive_error: float
    inside_wide: float

    @property
    def better_than_naive(self) -> bool:
        return self.error < self.naive_error

    def to_dict(self) -> dict[str, Any]:
        return {**asdict(self), "better_than_naive": self.better_than_naive}


def daily(bars: Sequence[Bar]) -> tuple[list[int], F, F]:
    """Full UTC days only: log realised volatility and high-low range as a share of price."""
    groups: dict[int, list[Bar]] = {}
    for b in bars:
        if b.closed:
            groups.setdefault(b.ts // DAY, []).append(b)
    days, vol, span = [], [], []
    for day, rows in sorted(groups.items()):
        if len(rows) != BARS_PER_DAY:
            continue
        prices = np.array([rows[0].open, *(b.close for b in rows)])
        rv = float((np.diff(np.log(prices)) ** 2).sum())
        width = (max(b.high for b in rows) - min(b.low for b in rows)) / rows[0].open
        if rv <= 0 or width <= 0:
            continue
        days.append(day * DAY)
        vol.append(0.5 * np.log(rv))
        span.append(np.log(width))
    return days, np.array(vol), np.array(span)


def _features(vol: F, at: int, day: int) -> F:
    """Known before the day starts. Weekends are flagged because gold barely moves while its main market is shut."""
    weekday = (day // DAY + 3) % 7
    flags = [float(weekday == d) for d in (5, 6, 0)]
    return np.array([1.0, vol[at - 1], vol[at - 5 : at].mean(), vol[at - 22 : at].mean(), *flags])


def forecast(bars: Sequence[Bar]) -> RangeForecast | None:
    days, vol, span = daily(bars)
    n = len(days)
    if n < WARMUP + 30:
        return None
    x = np.array([_features(vol, t, days[t] if t < n else days[-1] + DAY) for t in range(22, n + 1)])
    y = span[22:]
    errors, naive, weekly, misses, inside = [], [], [], list[float](), []
    for t in range(WARMUP - 22, len(y)):
        coef, *_ = np.linalg.lstsq(x[:t], y[:t], rcond=None)
        guess = float(x[t] @ coef)
        if len(misses) >= 30:
            inside.append(y[t] <= guess + np.quantile(misses, 0.8))
        errors.append((y[t] - guess) ** 2)
        naive.append((y[t] - y[t - 1]) ** 2)
        weekly.append((y[t] - y[[t - 7, t - 14, t - 21, t - 28]].mean()) ** 2)
        misses.append(float(y[t] - guess))
    coef, *_ = np.linalg.lstsq(x[:-1], y, rcond=None)
    guess = float(x[-1] @ coef)
    return RangeForecast(
        for_day=days[-1] + DAY,
        typical_pct=float(np.exp(guess + np.median(misses)) * 100),
        wide_pct=float(np.exp(guess + np.quantile(misses, 0.8)) * 100),
        scored_days=len(errors),
        error=float(np.sqrt(np.mean(errors))),
        naive_error=float(np.sqrt(min(np.mean(naive), np.mean(weekly)))),
        inside_wide=float(np.mean(inside)) if inside else float("nan"),
    )
