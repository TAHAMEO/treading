"""What may come next: where price should stay with a known chance, and, where a test showed one, a lean up or down.

The model is frozen. It learned from gold before 2019 and from Bitcoin and Ether before 2022. Because it cannot have seen the
candles on the chart, it is also marked on them each time: every past guess is compared with what really happened.
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from functools import cache
from pathlib import Path
from typing import Any

import numpy as np

from marketmind.features import trees
from marketmind.features.volatility import F, Series, atr
from marketmind.strategy.high_win import frame_numbers, straightness
from marketmind.strategy.score import FRAMES, calm_rank

HOUR = 3_600_000
STEPS = (1, 2, 4, 8, 24, 72)
WARM_UP = 300
SHOWN = 12


@cache
def model() -> dict[str, Any]:
    found: dict[str, Any] = json.loads(Path(__file__).with_name("prediction.json").read_text(encoding="utf-8"))
    for h in found["horizons"].values():
        h["range"] = {m: np.array(rows) for m, rows in h["range"].items()}
        if "up" in h:
            h["up"] = trees.unpack(h["up"])
    return found


def usual_size(close: F) -> F:
    """The usual size of a one-hour move, as a variance. Recent hours count most."""
    move = np.diff(np.log(close), prepend=np.log(close[:1]))
    out, value = np.zeros(len(move)), float(move[:100].var())
    for i, m in enumerate(move.tolist()):
        value = 0.97 * value + 0.03 * m * m
        out[i] = value
    return out


def _rows(s: Series, frames: Mapping[str, Series], size: F) -> F:
    ends = s.ts + HOUR
    hour, day = (ends / HOUR) % 24, (ends // (24 * HOUR) + 3) % 7
    logs = np.log(s.close)
    moves = []
    for n in STEPS:
        step = np.zeros(len(s))
        step[n:] = logs[n:] - logs[:-n]
        moves.append(step / np.sqrt(size * n + 1e-16))
    angle = np.floor(hour) / 24 * 6.283
    shape = (calm_rank(atr(s), s.close), straightness(s.close, 10), straightness(s.close, 40))
    return np.column_stack([*frame_numbers(ends, frames).values(), *shape, np.sin(angle), np.cos(angle), day, *moves])


def _later(s: Series, hours: int) -> F:
    """The move from each close to the close exactly so many hours later. Unknown where that candle is not there."""
    k = np.searchsorted(s.ts, s.ts + hours * HOUR)
    there = np.minimum(k, len(s) - 1)
    found = (k < len(s)) & (s.ts[there] == s.ts + hours * HOUR)
    return np.where(found, np.log(s.close[there] / s.close), np.nan)


def predict(s: Series, frames: Mapping[str, Series], market: str) -> dict[str, Any] | None:
    """`market` is gold, BTC or ETH. `s` holds closed 1-hour candles."""
    if len(s) < WARM_UP + 30 or any(f not in frames or len(frames[f]) < 60 for f in FRAMES):
        return None
    size = usual_size(s.close)
    rows = _rows(s, frames, size)
    hour = (((s.ts + HOUR) // HOUR) % 24).astype(np.int64)
    price, out = float(s.close[-1]), []
    for name, h in model()["horizons"].items():
        hours, tested = int(name), h["tested"][market]
        up = trees.chance(h["up"], rows) if "up" in h and tested["direction"] else None
        edges = np.exp(h["range"][market][hour] * np.sqrt(size * hours)[:, None]) * s.close[:, None]
        out.append(
            {
                "hours": hours, "until": int(s.ts[-1]) + (1 + hours) * HOUR, "up": None if up is None else float(up[-1]),
                "low": float(edges[-1, 0]), "half_low": float(edges[-1, 1]), "half_high": float(edges[-1, 2]),
                "high": float(edges[-1, 3]), "tested": tested, "live": _marks(s, hours, up, edges),
            }
        )  # fmt: skip
    return {"made_ts": int(s.ts[-1]) + HOUR, "price": price, "tested_on": model()["tested_on"], "horizons": out}


def _marks(s: Series, hours: int, up: F | None, edges: F) -> dict[str, Any]:
    """How its guesses on the chart's own candles turned out. They follow each other without overlap, so each counts once."""
    move = _later(s, hours)
    at = np.arange(len(s) - 1 - hours, WARM_UP, -hours)[::-1]
    at = at[np.isfinite(move[at]) & (move[at] != 0)]
    end = s.close[at] * np.exp(move[at])
    most = (end >= edges[at, 0]) & (end <= edges[at, 3])
    half = (end >= edges[at, 1]) & (end <= edges[at, 2])
    right = None if up is None else (up[at] > 0.5) == (move[at] > 0)
    last = [
        {
            "ts": int(s.ts[k]) + HOUR, "price": float(s.close[k]), "end": float(end[i]), "low": float(edges[k, 0]),
            "high": float(edges[k, 3]), "up": None if up is None else float(up[k]),
            "inside": bool(most[i]), "right": None if right is None else bool(right[i]),
        }
        for i, k in enumerate(at.tolist())
    ][-SHOWN:]  # fmt: skip
    share = {"inside_most": most, "inside_half": half, **({} if right is None else {"right": right})}
    return {
        "moments": len(at), "from": int(s.ts[at[0]]) + HOUR if len(at) else None,
        **{k: float(v.mean()) if len(at) else None for k, v in share.items()}, "last": last,
    }  # fmt: skip
