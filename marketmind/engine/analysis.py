"""Features for one instrument and timeframe, computed once per closed candle."""

from __future__ import annotations

from dataclasses import dataclass

from marketmind.core.clock import day_start
from marketmind.core.types import TIMEFRAMES, Bar
from marketmind.features import structure, volatility
from marketmind.features.orderflow import Profile, session_vwap, volume_profile
from marketmind.strategy.signals import Context

HIGHER = {"1m": "15m", "5m": "1h", "15m": "4h", "1h": "4h", "4h": "1d"}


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


def analyse(bars: list[Bar], timeframe: str) -> Analysis | None:
    s = volatility.to_series(bars)
    if len(s) < 60:
        return None
    v = volatility.compute(s)
    events, trend = structure.compute(s, v.atr, TIMEFRAMES[timeframe])
    recent = bars[-200:]
    return Analysis(
        timeframe,
        Context(s, v, events, TIMEFRAMES[timeframe]),
        int(trend[-1]),
        volatility.band_state(s, v),
        volume_profile(recent),
        session_vwap(bars, day_start(int(s.ts[-1]))) if TIMEFRAMES[timeframe] < TIMEFRAMES["4h"] else None,
    )
