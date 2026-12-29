"""Honest statistics: ranges instead of single numbers, and a penalty for every idea ever tried."""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import asdict, dataclass
from statistics import NormalDist
from typing import Any

import numpy as np

NORMAL = NormalDist()
EULER = 0.5772156649015329


@dataclass(frozen=True, slots=True)
class Summary:
    trades: int
    mean_r: float | None
    low: float | None
    high: float | None
    win_rate: float | None
    profit_factor: float | None
    worst_drop_r: float
    total_r: float
    sharpe: float | None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def sharpe(r: Sequence[float]) -> float | None:
    """Per trade, not per year."""
    x = np.asarray(r, dtype=np.float64)
    if len(x) < 3 or x.std(ddof=1) < 1e-12:
        return None
    return float(x.mean() / x.std(ddof=1))


def bootstrap_mean(r: Sequence[float], draws: int = 2000, block: int = 5) -> tuple[float, float] | None:
    """95% range of the average, resampling runs of neighbouring trades because they are related."""
    x = np.asarray(r, dtype=np.float64)
    n = len(x)
    if n < 20:
        return None
    rng = np.random.default_rng(12345)
    starts = rng.integers(0, n, (draws, math.ceil(n / block)))
    index = (starts[:, :, None] + np.arange(block)) % n
    means = x[index.reshape(draws, -1)[:, :n]].mean(axis=1)
    low, high = np.quantile(means, [0.025, 0.975])
    return float(low), float(high)


def worst_drop(r: Sequence[float]) -> float:
    curve = np.concatenate(([0.0], np.cumsum(np.asarray(r, dtype=np.float64))))
    return float((np.maximum.accumulate(curve) - curve).max())


def summarise(r: Sequence[float]) -> Summary:
    x = np.asarray(r, dtype=np.float64)
    if len(x) == 0:
        return Summary(0, None, None, None, None, None, 0.0, 0.0, None)
    span = bootstrap_mean(r)
    losses = float(-x[x < 0].sum())
    return Summary(
        len(x), float(x.mean()), span[0] if span else None, span[1] if span else None, float((x > 0).mean()),
        float(x[x > 0].sum()) / losses if losses > 0 else None, worst_drop(r), float(x.sum()), sharpe(r),
    )  # fmt: skip


def expected_best_sharpe(tries: int, trades: int) -> float:
    """The best result luck alone would give after this many tries (Bailey and Lopez de Prado, 2014).

    Ideas with no edge still differ by luck, by 1 / sqrt(trades). The paper uses the spread seen between the tries instead,
    but a good idea tried beside poor ones widens that spread, and so raises the bar against itself.
    """
    if tries < 2:
        return 0.0
    inv = NORMAL.inv_cdf
    return ((1 - EULER) * inv(1 - 1 / tries) + EULER * inv(1 - 1 / (tries * math.e))) / math.sqrt(trades - 1)


def deflated_sharpe(r: Sequence[float], tries: int) -> float | None:
    """Probability that the true Sharpe beats the best that luck would give. 0.95 or more is needed."""
    s = sharpe(r)
    n = len(r)
    if s is None or n < 20:
        return None
    x = np.asarray(r, dtype=np.float64)
    z = (x - x.mean()) / x.std()
    skew, kurt = float((z**3).mean()), float((z**4).mean())
    spread = 1 - skew * s + (kurt - 1) / 4 * s * s
    if spread <= 0:
        return None
    return NORMAL.cdf((s - expected_best_sharpe(tries, n)) * math.sqrt(n - 1) / math.sqrt(spread))
