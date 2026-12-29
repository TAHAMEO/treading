"""What every indicator and every candle length says right now, and what following it did, in numbers that can be compared."""

from __future__ import annotations

import math
from dataclasses import dataclass
from functools import lru_cache
from typing import Any

import numpy as np

from marketmind.core.instruments import Instrument
from marketmind.engine import plan
from marketmind.engine.analysis import Analysis
from marketmind.features.indicators import INDICATORS
from marketmind.research import indicators
from marketmind.strategy import score
from marketmind.strategy.signals import RANGE_BARS, STOP_ATR

SHOWN_TRADES = 60
YEARS = 4000
BLOCK = 10
"""Results are drawn in runs of ten trades, because good and bad spells come together."""


@dataclass(frozen=True, slots=True)
class Insight:
    rows: list[dict[str, Any]]
    frame: dict[str, Any]


def look(a: Analysis, inst: Instrument) -> Insight:
    ctx = a.context
    ts, close = ctx.s.ts, ctx.s.close
    rows = []
    for ind in INDICATORS.values():
        found = np.nan_to_num(ind.fn(ctx.s))
        at = np.flatnonzero(found)
        last = int(at[-1]) if len(at) else None
        results = indicators.trades(ctx, ind.id, inst.costs)
        now = None
        if last is not None:
            now = {
                "side": "long" if found[last] > 0 else "short", "bars_ago": len(ts) - 1 - last,
                "ts": int(ts[last]), "price": float(close[last]),
            }  # fmt: skip
        rows.append(
            {
                "id": ind.id, "name": ind.name, "kind": ind.kind, "what": ind.what, "signal": ind.signal, "now": now,
                "score": plan.score([t.r for t in results]),
                "trades": [
                    {"side": t.side, "from": int(ts[t.entry_index]), "to": int(ts[t.exit_index]), "entry": t.entry,
                     "exit": t.exit, "stop": t.stop, "r": t.r, "reason": t.reason, "half_ts": None}
                    for t in results[-SHOWN_TRADES:]
                ],
            }
        )  # fmt: skip
    return Insight(rows, _frame(a, inst, rows))


def _frame(a: Analysis, inst: Instrument, rows: list[dict[str, Any]]) -> dict[str, Any]:
    """One candle length in one line."""
    ctx = a.context
    s, atr = ctx.s, ctx.v.atr
    price, size = float(s.close[-1]), float(atr[-1])
    average = float(ctx.v.ema_slow[-1]) if len(s) else float("nan")
    high, low = float(s.high[-RANGE_BARS:].max()), float(s.low[-RANGE_BARS:].min())
    sides = [r["now"]["side"] for r in rows if r["now"]]
    known = size > 0 and not math.isnan(average)
    calm = score.calm_rank(atr[-score.CALM_BARS :], s.close[-score.CALM_BARS :])
    return {
        "trend": int(np.sign(price - average)) if known else 0, "buys": sides.count("long"), "sells": sides.count("short"),
        "move": (price - float(s.close[-1 - score.RUN_BARS])) / size if known and len(s) > score.RUN_BARS else None,
        "place": (price - low) / (high - low) if high > low else None, "high": high, "low": low,
        "restless": float(calm[-1]) if len(s) >= score.CALM_BARS else None,
        "cost": float(score.cost_share(inst.costs, s.close[-1:], STOP_ATR * atr[-1:])[0]) if size > 0 else None,
        "closed_ts": int(s.ts[-1]) + ctx.timeframe_ms,
    }  # fmt: skip


def agreement(frames: list[dict[str, Any]]) -> dict[str, int]:
    trends = [f["trend"] for f in frames]
    return {"up": trends.count(1), "down": trends.count(-1), "all": len(frames)}


@lru_cache(maxsize=64)
def expect(idea: str, risk_pct: float) -> dict[str, Any]:
    """What a year could look like: the idea's own past results, drawn again and again in a new order."""
    check = plan.long_check()["ideas"][idea]
    r, count = np.array(check["results"]), round(check["per_year"])
    if not len(r):
        raise ValueError("This idea has no results to draw from.")
    rng = np.random.default_rng(1)
    starts = rng.integers(0, len(r), (YEARS, count // BLOCK + 1))
    order = (starts[:, :, None] + np.arange(BLOCK)).reshape(YEARS, -1)[:, :count] % len(r)
    drawn = r[order]
    money = np.cumprod(np.maximum(1 + drawn * risk_pct / 100, 0), axis=1)
    money = np.concatenate([np.ones((YEARS, 1)), money], axis=1)
    fall = 1 - (money / np.maximum.accumulate(money, axis=1)).min(axis=1)
    lost, run, longest = drawn <= 0, np.zeros(YEARS, dtype=int), np.zeros(YEARS, dtype=int)
    for k in range(count):
        run = np.where(lost[:, k], run + 1, 0)
        longest = np.maximum(longest, run)
    points = np.linspace(0, count, 25).round().astype(int)
    fan = np.quantile(money[:, points], [0.05, 0.25, 0.5, 0.75, 0.95], axis=0) - 1
    end = money[:, -1] - 1
    return {
        "idea": idea, "risk_pct": risk_pct, "trades": count, "years": YEARS, "drawn_from": len(r),
        "typical": float(np.median(end)), "bad": float(np.quantile(end, 0.05)), "good": float(np.quantile(end, 0.95)),
        "losing_year": float((end < 0).mean()),
        "fall": float(np.median(fall)), "bad_fall": float(np.quantile(fall, 0.95)),
        "losing_run": int(np.median(longest)), "bad_losing_run": int(np.quantile(longest, 0.95)),
        "points": points.tolist(), "fan": fan.tolist(),
    }  # fmt: skip
