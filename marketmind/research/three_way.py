"""Forecasts in three parts: the chance that price ends clearly up, clearly down, or about where it is, and the range.

"About where it is" (flat) means a move smaller than a round trip costs, or a quarter of the usual move, whichever is more.
The middle price is today's price: on years the models never saw, no other middle came closer (docs/plan/PLAN_5.md, L5).
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from functools import cache
from pathlib import Path
from typing import Any

import numpy as np

from marketmind.core.instruments import CostModel
from marketmind.features import trees
from marketmind.features.volatility import F, Series
from marketmind.research import prediction
from marketmind.strategy.score import FRAMES

FILE = Path(__file__).with_name("three_way.json")
TABLE, TREES = "table-5.0", "trees-5.0"
HOURS = (1, 4, 24)
FLAT_SHARE = 0.25
GRID = np.array([0.05, 0.15, 0.25, 0.35, 0.5, 0.65, 0.8, 1.0, 1.25, 1.5, 2.0, 2.5, 3.0, 4.0])
"""Sizes of a move, counted in usual moves, at which the tables say how many moves were bigger."""
SMOOTH = 300
"""An hour's own counts are mixed with this many moments of all hours."""
LEAST_ROWS = 2000


@cache
def model() -> dict[str, Any]:
    found: dict[str, Any] = json.loads(FILE.read_text(encoding="utf-8"))
    for h in found["horizons"].values():
        h["bigger"] = {m: np.array(x) for m, x in h["bigger"].items()}
        h["trees"] = [trees.unpack(t) for t in h["trees"]]
    return found


def market_of(symbol: str) -> str:
    """What the models call a market. Everything that is not Bitcoin or Ether here is gold."""
    return {"BTC-PERP": "BTC", "ETH-PERP": "ETH"}.get(symbol, "gold")


def round_trip(costs: CostModel, price: float) -> float:
    """What getting in and out costs, as a share of the price."""
    return 2 * float(costs.fee_bps) / 10_000 + (2 * float(costs.slippage) + float(costs.assumed_spread)) / price


def shares(bigger: F, size: float) -> tuple[float, float]:
    """The chance of a move up and of a move down of more than `size` usual moves, read between the points of a table."""
    return float(np.interp(size, GRID, bigger[:, 0])), float(np.interp(size, GRID, bigger[:, 1]))


def forecast(
    s: Series, frames: Mapping[str, Series], market: str, costs: CostModel, name: str, learned: dict[str, Any] | None = None
) -> list[dict[str, Any]] | None:
    """One line for each horizon, from the newest closed 1-hour candle. `learned` are numbers made on this computer."""
    if len(s) < prediction.WARM_UP + 30 or any(f not in frames or len(frames[f]) < 60 for f in FRAMES):
        return None
    size = prediction.usual_size(s.close)
    rows = prediction._rows(s, frames, size)[-1:]
    price, hour = float(s.close[-1]), int((s.ts[-1] + prediction.HOUR) // prediction.HOUR % 24)
    made, out = int(s.ts[-1]) + prediction.HOUR, []
    for hours in HOURS:
        h, old = model()["horizons"][str(hours)], prediction.model()["horizons"][str(hours)]
        usual = float(np.sqrt(size[-1] * hours))
        band = max(round_trip(costs, price), FLAT_SHARE * usual)
        bigger, spread = h["bigger"][market][hour], old["range"][market][hour]
        if learned is not None:
            mine = learned["horizons"][str(hours)]
            bigger, spread = np.array(mine["bigger"][market][hour]), np.array(mine["range"][market][hour])
        up, down = shares(bigger, band / usual)
        if name == TREES:
            x = np.column_stack([rows, [band / usual]])
            raw = np.array([trees.total(t, x)[0] for t in h["trees"]])
            down, _, up = (np.exp(raw - raw.max()) / np.exp(raw - raw.max()).sum()).tolist()
        else:
            # Only where a test showed a lean does one side get more than the other.
            lean = trees.chance(old["up"], rows)[0] if "up" in old and old["tested"][market]["direction"] else 0.5
            up, down = (up + down) * lean, (up + down) * (1 - lean)
        low, half_low, half_high, high = (price * np.exp(spread * usual)).tolist()
        out.append(
            {
                "hours": hours, "made_ts": made, "until_ts": made + hours * prediction.HOUR, "price": price, "low": low,
                "half_low": half_low, "mid": price, "half_high": half_high, "high": high, "up": float(up),
                "flat": float(1 - up - down), "down": float(down), "band": float(band),
            }
        )  # fmt: skip
    return out if all(sound(x) for x in out) else None


def sound(x: Mapping[str, Any]) -> bool:
    """A forecast that contradicts itself is not given: chances must add up to one and the prices must be in order."""
    parts = (x["up"], x["flat"], x["down"])
    prices = (x["low"], x["half_low"], x["half_high"], x["high"])
    whole = all(np.isfinite(v) for v in (*parts, *prices, x["band"]))
    ordered = 0 < prices[0] <= prices[1] <= prices[2] <= prices[3] and x["low"] <= x["mid"] <= x["high"]
    return bool(whole and ordered and all(0 <= p <= 1 for p in parts) and abs(sum(parts) - 1) < 1e-6)


def tables(s: Series, until: int) -> dict[int, dict[str, Any]]:
    """Learns the two tables from 1-hour candles. Nothing that ended after `until` is used."""
    size, out = prediction.usual_size(s.close), {}
    hour = ((s.ts + prediction.HOUR) // prediction.HOUR) % 24
    for hours in HOURS:
        move = prediction._later(s, hours) / np.sqrt(size * hours)
        use = np.isfinite(move) & (np.arange(len(s)) > prediction.WARM_UP)
        use &= s.ts + (1 + hours) * prediction.HOUR <= until
        if use.sum() < LEAST_ROWS:
            raise ValueError("Too little history to learn from. Download the history of this market first.")
        every = np.array([[np.mean(move[use] > g), np.mean(move[use] < -g)] for g in GRID])
        bigger, spread = [], []
        for k in range(24):
            z = move[use & (hour == k)]
            counts = np.array([[np.sum(z > g), np.sum(z < -g)] for g in GRID])
            bigger.append(((counts + SMOOTH * every) / (len(z) + SMOOTH)).round(4).tolist())
            own = z if len(z) >= 200 else move[use]
            spread.append(np.quantile(own, (0.1, 0.25, 0.75, 0.9)).round(4).tolist())
        out[hours] = {"bigger": bigger, "range": spread, "rows": int(use.sum())}
    return out
