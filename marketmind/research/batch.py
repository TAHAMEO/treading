"""Runs many tests at once, each group in its own process, so live prices keep moving while the computer works."""

from __future__ import annotations

import sqlite3
from collections.abc import Sequence
from contextlib import closing
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from marketmind.core.instruments import INSTRUMENTS
from marketmind.data import history
from marketmind.features.volatility import to_series
from marketmind.research import backtest
from marketmind.strategy import score


@dataclass(frozen=True, slots=True)
class Test:
    symbol: str
    strategy: str
    timeframe: str
    cost_symbol: str
    past_trials: int


def run_group(path: Path, until: int, tests: Sequence[Test]) -> list[dict[str, Any]]:
    """Tests that share one market and candle length, so candles, features and yardsticks are worked out once."""
    first = tests[0]
    with closing(sqlite3.connect(path)) as db:
        bars = [b for b in history.load(db, first.symbol) if b.ts <= until]
    frames = {f: to_series(history.resample(bars, f)) for f in score.FRAMES}
    shared = backtest.Shared(history.resample(bars, first.timeframe), first.timeframe, frames)
    return [backtest.study(shared, t.strategy, INSTRUMENTS[t.cost_symbol].costs, t.past_trials) for t in tests]
