"""The "High win rate" idea: breakouts and dips that two frozen scorers like, closed in full at half the risk.

One scorer is a logistic regression on ten numbers, the other 250 small decision trees on 45 numbers. Both learned only from
trades that ended before 2019 (crypto: 2022). How they were trained and judged is written in docs/plan/RESEARCH_4.md.
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from functools import cache
from pathlib import Path
from typing import Any

import numpy as np
from numpy.typing import NDArray

from marketmind.core.instruments import CostModel
from marketmind.core.types import TIMEFRAMES
from marketmind.features import trees
from marketmind.features.basics import before, channel, directional, rsi, shift
from marketmind.features.indicators import INDICATORS
from marketmind.features.volatility import F, Series, atr, ema, rolling_max, rolling_min, sma
from marketmind.strategy.score import FRAMES, RUN_BARS, calm_rank, cost_share

RANGES = (20, 55, 120)
STOP_ATR = 3.0
TARGET = 0.5
BREAKOUT_NEEDS = 0.70
DIP_NEEDS = 0.72
OPINIONS = tuple(k for k in INDICATORS if k != "look_alike")
"""Their shared opinion is one of the 45 numbers. Look-alikes is left out because it is slow."""


@cache
def model() -> dict[str, Any]:
    found: dict[str, Any] = json.loads(Path(__file__).with_name("high_win.json").read_text(encoding="utf-8"))
    for family in ("brk", "dip"):
        found[family]["trees"] = trees.unpack(found[family]["trees"])
    return found


def by_logistic(family: str, rows: F) -> F:
    m, names = model()[family]["logistic"], model()["names"]
    x = rows[:, [names.index(n) for n in model()["logistic_names"]]]
    x = np.where(np.isfinite(x), np.clip(x, -50, 2000), np.array(m["median"]))
    return trees.share(((x - np.array(m["mean"])) / np.array(m["scale"])) @ np.array(m["weights"]) + m["intercept"])


def chance(family: str, rows: F) -> F:
    """Breakouts are judged by both scorers together, dips by the trees alone, as it was fixed before the test."""
    b = trees.chance(model()[family]["trees"], rows)
    if family == "dip":
        return b
    a = by_logistic(family, rows)
    return trees.share((np.log(a / (1 - a)) + np.log(b / (1 - b))) / 2)


def frame_numbers(ends: NDArray[np.int64], frames: Mapping[str, Series]) -> dict[str, F]:
    """Five numbers for each of the five candle lengths, as known at each moment in `ends`."""
    out: dict[str, F] = {}
    with np.errstate(divide="ignore", invalid="ignore"):
        for name in FRAMES:
            s = frames[name]
            size, middle = atr(s), ema(s.close, 50)
            k = np.searchsorted(s.ts + TIMEFRAMES[name], ends, side="right") - 1
            values = {
                "dist": (s.close - middle) / size, "slope": (middle - shift(middle, 10)) / size,
                "rsi": (rsi(s.close, 14) - 50) / 10, "adx": directional(s)[0] / 10,
                "mom": (s.close - shift(s.close, 20)) / size,
            }  # fmt: skip
            for key, v in values.items():
                out[f"{key}_{name}"] = np.where(k >= 0, v[np.maximum(k, 0)], np.nan)
    return out


def _held(x: F) -> tuple[F, NDArray[np.int64]]:
    """The last signal that was not zero, and how many candles ago it came."""
    n = np.arange(len(x))
    at = np.maximum.accumulate(np.where(x != 0, n, 0))
    return x[at], n - at


def straightness(close: F, w: int) -> F:
    """How much of the way travelled in `w` candles was progress: 1 is a straight line, 0 is going nowhere."""
    way = np.cumsum(np.abs(np.diff(close, prepend=close[:1])))
    out = np.full(len(close), np.nan)
    if len(close) > w:
        out[w:] = np.abs(close[w:] - close[:-w]) / np.maximum(way[w:] - way[:-w], 1e-12)
    return out


def find(s: Series) -> dict[str, F]:
    """Every signal by family: 1 to buy, -1 to sell."""
    out = {}
    for w in RANGES:
        high, low = channel(s, w)
        out[f"break{w}"] = np.where(s.close > high, 1.0, np.where(s.close < low, -1.0, 0.0))
    long_average, short = ema(s.close, 200), rsi(s.close, 2)
    was = before(short)
    buy = (s.close > long_average) & (short < 10) & (was >= 10)
    sell = (s.close < long_average) & (short > 90) & (was <= 90)
    out["dip"] = np.where(buy, 1.0, np.where(sell, -1.0, 0.0))
    return out


def judge(s: Series, frames: Mapping[str, Series], costs: CostModel, step: int) -> list[tuple[int, int, str, float]]:
    """(candle, side, family, stated chance) for every signal. Nothing is said while any candle length is still unknown."""
    if len(s) < 250 or any(f not in frames or len(frames[f]) < 60 for f in FRAMES):
        return []
    size, ends = atr(s), s.ts + step
    ready = (size > 0) & np.isfinite(calm_rank(size, s.close))
    found = {k: np.where(ready, v, 0.0) for k, v in find(s).items()}
    wide = frame_numbers(ends, frames)
    opinions = np.column_stack([_held(np.nan_to_num(INDICATORS[k].fn(s)))[0] for k in OPINIONS])
    move = np.diff(np.log(s.close), prepend=np.log(s.close[:1]))
    with np.errstate(divide="ignore", invalid="ignore"):
        skew = sma(move**3, 100) / np.maximum(sma(move**2, 100), 1e-18) ** 1.5
        drift = size / atr(s, 100)
    high250, low250 = rolling_max(s.high, 250), rolling_min(s.low, 250)
    day, hour = max(TIMEFRAMES["1d"] // step, 2), (ends / 3_600_000) % 24
    calm, slow, fast = calm_rank(size, s.close), straightness(s.close, 40), straightness(s.close, 10)
    out: list[tuple[int, int, str, float]] = []
    for name, signal in found.items():
        family, w = ("dip", 20) if name == "dip" else ("brk", int(name[5:]))
        i = np.flatnonzero(signal)
        i = i[np.all([np.isfinite(wide[f"dist_{f}"][i]) for f in FRAMES], axis=0)] if len(i) else i
        if not len(i):
            continue
        way, a, close = signal[i], size[i], s.close[i]
        high, low = (x[i] for x in channel(s, w))
        same = opinions[i] * way[:, None]
        columns = {
            **{k: v[i] if k.startswith("adx") else v[i] * way for k, v in wide.items()},
            "vol_rank": calm[i],
            "break_size": np.where(way > 0, close - high, low - close) / a,
            "range_atr": (high - low) / a,
            "body": way * (close - s.open[i]) / a,
            "close_pos": np.where(way > 0, close - s.low[i], s.high[i] - close) / (s.high[i] - s.low[i] + 1e-12),
            "cost": cost_share(costs, close, STOP_ATR * a),
            "hour_sin": np.sin(hour[i] / 24 * 6.283), "hour_cos": np.cos(hour[i] / 24 * 6.283),
            "run": way * (close - s.close[np.maximum(i - RUN_BARS, 0)]) / a,
            "N": np.full(len(i), float(w)), "tf": np.full(len(i), step / 60_000),
            "agree": np.sum([way * wide[f"dist_{f}"][i] > 0 for f in FRAMES], axis=0),
            "ind_share": (same > 0).mean(axis=1) - (same < 0).mean(axis=1),
            "vol_ratio": drift[i], "er10": fast[i], "er40": slow[i],
            "place250": np.where(way > 0, close - low250[i], high250[i] - close) / np.maximum(high250[i] - low250[i], 1e-12),
            "day_move": way * (close - s.close[np.maximum(i - day, 0)]) / a,
            "skew": way * skew[i], "fresh": _held(signal)[1][np.maximum(i - 1, 0)],
        }  # fmt: skip
        rows = np.column_stack([columns[n] for n in model()["names"]]).astype(np.float64)
        said = chance(family, rows)
        out += [(int(k), int(d), family, float(p)) for k, d, p in zip(i, way, said, strict=True)]
    return sorted(out)
