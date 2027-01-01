"""Features for one instrument and timeframe, computed once per closed candle."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass

from marketmind.core.clock import day_start
from marketmind.core.instruments import CostModel
from marketmind.core.types import TIMEFRAMES, Bar
from marketmind.features import structure, volatility
from marketmind.features.orderflow import Profile, session_vwap, volume_profile
from marketmind.features.volatility import Series
from marketmind.strategy.score import votes
from marketmind.strategy.signals import Context

HIGHER = {
    "1m": "15m", "5m": "1h", "10m": "1h", "15m": "4h", "30m": "4h", "1h": "4h", "2h": "1d", "3h": "1d", "4h": "1d",
}  # fmt: skip


@dataclass(frozen=True, slots=True)
class Analysis:
    timeframe: str
    context: Context
    trend: int
    state: str
    profile: Profile | None
    vwap: float | None

    @property
    def last_ts(self) -> int:
        return int(self.context.s.ts[-1])


def analyse(bars: list[Bar], timeframe: str, frames: Mapping[str, Series], costs: CostModel) -> Analysis | None:
    s = volatility.to_series(bars)
    if len(s) < 60:
        return None
    v = volatility.compute(s)
    events, trend = structure.compute(s, v.atr, TIMEFRAMES[timeframe])
    recent = bars[-200:]
    return Analysis(
        timeframe,
        Context(s, v, events, TIMEFRAMES[timeframe], votes(s.ts + TIMEFRAMES[timeframe], frames), costs, frames),
        int(trend[-1]),
        volatility.band_state(s, v),
        volume_profile(recent),
        session_vwap(bars, day_start(int(s.ts[-1]))) if TIMEFRAMES[timeframe] < TIMEFRAMES["4h"] else None,
    )
