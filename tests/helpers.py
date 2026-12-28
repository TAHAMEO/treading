from __future__ import annotations

import numpy as np

from marketmind.core.types import Bar

STEP = 900_000
START = 1_760_000_400_000 - 1_760_000_400_000 % STEP


def random_bars(n: int, seed: int = 1, price: float = 3000.0, vol: float = 3.0, step: int = STEP) -> list[Bar]:
    rng = np.random.default_rng(seed)
    out, last = [], price
    level = 0.0
    for i in range(n):
        level = 0.95 * level + rng.normal(0, 0.25)
        size = vol * float(np.exp(level))
        path = last + np.cumsum(rng.normal(0, size / 3, 9))
        path = np.maximum(np.round(np.concatenate(([last], path)), 1), 1.0)
        out.append(Bar(START + i * step, path[0], path.max(), path.min(), path[-1], float(rng.integers(1, 500))))
        last = float(path[-1])
    return out
