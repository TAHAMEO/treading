"""One fair test for every indicator: the same stop and a target just as far away, so a coin flip wins half the time."""

from __future__ import annotations

import json
from functools import cache
from pathlib import Path
from typing import Any

import numpy as np

from marketmind.core.instruments import CostModel
from marketmind.core.types import Side
from marketmind.features.indicators import INDICATORS
from marketmind.research import backtest
from marketmind.strategy.signals import Context, Signal

STOP_ATR = 2.0
ANY_COST = 1e9
CHECK = Path(__file__).with_name("indicator_check.json")


@cache
def check() -> dict[str, Any]:
    """The result over many years, made by scripts/indicator_check.py with the code below."""
    found: dict[str, Any] = json.loads(CHECK.read_text(encoding="utf-8"))
    return found


def signals(ctx: Context, indicator: str) -> list[Signal]:
    found = INDICATORS[indicator].fn(ctx.s)
    out = []
    for i in np.flatnonzero(np.nan_to_num(found) * (ctx.v.atr > 0)).tolist():
        up = found[i] > 0
        close, gap = float(ctx.s.close[i]), STOP_ATR * float(ctx.v.atr[i])
        out.append(
            Signal(i, Side.LONG if up else Side.SHORT, close - gap if up else close + gap, 1.0, INDICATORS[indicator].name)
        )
    return out


def trades(ctx: Context, indicator: str, costs: CostModel, keep_open: bool = False) -> list[backtest.Result]:
    return backtest.simulate(ctx, signals(ctx, indicator), costs, ANY_COST, keep_open)
