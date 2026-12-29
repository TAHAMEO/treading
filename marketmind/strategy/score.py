"""The scorer: how likely a breakout is to work out, learned from about 380,000 earlier ones in nine markets.

A logistic regression, so every part of its answer can be shown. It learned only from trades that ended before 2019 (crypto:
2022), was then frozen, and is judged on the years after that. See docs/plan/RESEARCH.md, section 6. The code that trained it
is kept in docs/plan/lab.
"""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from functools import cache
from pathlib import Path
from typing import Any

import numpy as np
from numpy.typing import NDArray

from marketmind.core.instruments import CostModel
from marketmind.core.types import TIMEFRAMES
from marketmind.features.volatility import F, Series, ema

FRAMES = ("30m", "1h", "2h", "4h", "1d")
"""The candle lengths that vote. Each one is for or against a trade: price on which side of its 50-candle average."""
VOTE_BARS = 50
CALM_BARS = 250
RUN_BARS = 5
WORDS = {
    "vol_rank": ("The market was calm before it", "The market was already restless"),
    "break_size": ("The size of the break", "The size of the break"),
    "range_atr": ("It broke out of a narrow range", "The range it left was already wide"),
    "body": ("A strong candle in the direction of the trade", "A weak candle"),
    "close_pos": ("Where the candle closed", "Where the candle closed"),
    "cost": ("Trading costs are small for this stop", "Trading costs are large for this stop"),
    "run": ("The last candles pushed the same way", "Little push in the last candles"),
    "N": ("The length of the range", "The length of the range"),
    "tf": ("Longer candles are more reliable", "Shorter candles are less reliable"),
    "agree": ("Most timeframes point the same way", "The timeframes disagree"),
}


@cache
def model() -> dict[str, Any]:
    found: dict[str, Any] = json.loads(Path(__file__).with_name("scorer.json").read_text(encoding="utf-8"))
    return found


def votes(ends: NDArray[np.int64], frames: Mapping[str, Series]) -> dict[str, F]:
    """For each voting candle length, +1 above and -1 below its average, as known at each moment in `ends`. Unknown is nan."""
    out = {}
    for name in FRAMES:
        s = frames.get(name)
        vote = np.full(len(ends), np.nan)
        if s is not None and len(s) >= VOTE_BARS:
            sides = np.sign(s.close - ema(s.close, VOTE_BARS))
            k = np.searchsorted(s.ts + TIMEFRAMES[name], ends, side="right") - 1
            vote = np.where(k >= 0, sides[np.maximum(k, 0)], np.nan)
        out[name] = vote
    return out


def calm_rank(atr: F, close: F) -> F:
    """Share of the last 250 candles that moved less than this one, for their price."""
    x = atr / close
    out = np.full(len(x), np.nan)
    if len(x) >= CALM_BARS:
        win = np.lib.stride_tricks.sliding_window_view(x, CALM_BARS)
        # In parts, so years of 5-minute candles do not fill the memory.
        for a in range(0, len(win), 20_000):
            part = win[a : a + 20_000]
            out[CALM_BARS - 1 + a : CALM_BARS - 1 + a + len(part)] = (part < part[:, -1:]).mean(axis=1)
    return out


def cost_share(costs: CostModel, price: F, gap: F) -> F:
    """What a round trip costs, as a share of the distance to the stop."""
    paid = 2 * float(costs.slippage) + float(costs.assumed_spread) + 2 * price * float(costs.fee_bps) / 10_000
    return np.asarray(paid / gap, dtype=np.float64)


def chance(rows: F) -> F:
    """The scorer's stated chance for each row of the ten numbers."""
    m = model()
    x = np.where(np.isfinite(rows), np.clip(rows, -50, 2000), np.array(m["median"]))
    total = np.clip(_parts(x).sum(axis=1) + m["intercept"], -50, 50)
    return np.asarray(1 / (1 + np.exp(-total)), dtype=np.float64)


def _parts(x: F) -> F:
    m = model()
    return np.asarray((x - np.array(m["mean"])) / np.array(m["scale"]) * np.array(m["weights"]), dtype=np.float64)


def reasons(row: Sequence[float], count: int = 3) -> list[dict[str, Any]]:
    """What moved the score most for this one breakout, in plain words."""
    m = model()
    parts = _parts(np.where(np.isfinite(row), np.clip(row, -50, 2000), np.array(m["median"])).reshape(1, -1))[0]
    order = [i for i in np.argsort(-np.abs(parts)).tolist() if m["names"][i] not in ("N", "break_size", "close_pos")]
    return [{"text": WORDS[m["names"][i]][0 if parts[i] > 0 else 1], "helps": bool(parts[i] > 0)} for i in order[:count]]
