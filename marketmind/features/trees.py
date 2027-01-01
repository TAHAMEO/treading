"""Small decision trees, trained elsewhere and frozen. This only walks down them."""

from __future__ import annotations

from typing import Any

import numpy as np

from marketmind.features.volatility import F


def unpack(t: dict[str, Any]) -> dict[str, Any]:
    """Turns the lists of a stored set of trees into arrays."""
    whole = ("root", "feature", "left", "right", "missing_left")
    return {k: np.array(v, dtype=np.int64 if k in whole else np.float64) for k, v in t.items()}


def share(total: F) -> F:
    return np.asarray(1 / (1 + np.exp(-np.clip(total, -50, 50))), dtype=np.float64)


def chance(t: dict[str, Any], rows: F) -> F:
    return share(total(t, rows))


def total(t: dict[str, Any], rows: F) -> F:
    """Every row walks down all trees at once. An unknown number goes the way the tree learned for unknown numbers."""
    at = np.repeat(t["root"][None, :], len(rows), axis=0)
    row = np.arange(len(rows))[:, None]
    while True:
        feature = t["feature"][at]
        if (feature < 0).all():
            return np.asarray(t["value"][at].sum(axis=1), dtype=np.float64)
        x = rows[row, np.maximum(feature, 0)]
        left = np.where(np.isfinite(x), x <= t["threshold"][at], t["missing_left"][at] == 1)
        at = np.where(feature < 0, at, np.where(left, t["left"][at], t["right"][at]))
