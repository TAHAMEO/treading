"""What each idea is waiting for on one chart, where a trade would start and stop, and what it did on these candles.

The same signal and simulator code as the tests, so the zones on the chart are the zones that would be traded.
"""

from __future__ import annotations

import json
from collections.abc import Sequence
from functools import cache
from pathlib import Path
from typing import Any

import numpy as np

from marketmind.core.instruments import Instrument
from marketmind.core.types import Side
from marketmind.engine.analysis import Analysis
from marketmind.features.volatility import SQUEEZE_RANK
from marketmind.research import backtest
from marketmind.strategy import high_win
from marketmind.strategy import score as scorer
from marketmind.strategy.signals import (
    HALF_AT,
    RANGE_BARS,
    STOP_ATR,
    STRATEGIES,
    Params,
    breakouts,
    judged,
    needed,
)

LONG_CHECK = Path(backtest.__file__).with_name("long_check.json")
SHOWN_TRADES = 60
AHEAD = 0.03
"""An average below this many R is nothing: one slightly worse price would eat it."""


@cache
def long_check() -> dict[str, Any]:
    result: dict[str, Any] = json.loads(LONG_CHECK.read_text(encoding="utf-8"))
    return result


@cache
def win_dial() -> dict[str, Any]:
    """The same signals closed at different targets: how the share of wins and the money change together."""
    found: dict[str, Any] = json.loads(LONG_CHECK.with_name("win_dial.json").read_text(encoding="utf-8"))
    return found


@cache
def cost_cases() -> dict[str, Any]:
    """Every idea that may trade, with costs as they are, half more, and double."""
    found: dict[str, Any] = json.loads(LONG_CHECK.with_name("cost_cases.json").read_text(encoding="utf-8"))
    return found


def market_group(inst: Instrument) -> str:
    """Which part of the long check speaks for a market. Gold depends on whose costs are paid."""
    if not inst.is_gold:
        return "crypto"
    return "gold_okx" if inst.costs.fee_bps >= 2 else "gold_broker"


def checked(strategy: str, inst: Instrument) -> dict[str, Any]:
    """The long check of an idea, without its long list of single results."""
    found = {k: v for k, v in long_check()["ideas"][strategy].items() if k != "results"}
    return {**found, "group": market_group(inst)}


def earned(strategy: str, inst: Instrument) -> bool:
    """Whether the long check left the idea ahead at the low end of its range, and clearly ahead at this market's costs."""
    found = long_check()["ideas"][strategy]
    return bool(found["all"]["low"] > 0 and found["groups"][market_group(inst)]["mean_r"] >= AHEAD)


def score(r: Sequence[float]) -> dict[str, float | int | None]:
    """Win and loss counts. Nothing is worked out from trades that do not exist."""
    wins, losses = [x for x in r if x > 0], [x for x in r if x <= 0]
    return {
        "trades": len(r), "wins": len(wins), "losses": len(losses),
        "win_rate": len(wins) / len(r) if r else None,
        "average_win": sum(wins) / len(wins) if wins else None,
        "average_loss": sum(losses) / len(losses) if losses else None,
        "mean_r": sum(r) / len(r) if r else None, "total_r": sum(r),
    }  # fmt: skip


def _level(side: Side, price: float, stop: float, reward: float, half: float = 0.0) -> dict[str, Any]:
    return {
        "side": side, "price": price, "stop": stop,
        "target": price + reward * (price - stop) if reward else None,
        "half": price + half * (price - stop) if half else None,
    }  # fmt: skip


def _range(a: Analysis, atr: float, half: float) -> tuple[str, list[dict[str, Any]]]:
    s = a.context.s
    high, low = float(s.high[-RANGE_BARS:].max()), float(s.low[-RANGE_BARS:].min())
    gap = STOP_ATR * atr
    levels = [_level(Side.LONG, high, high - gap, 0.0, half), _level(Side.SHORT, low, low + gap, 0.0, half)]
    return f"Waiting for a candle to close outside the range of the last {RANGE_BARS} candles.", levels


def _smart(a: Analysis, atr: float) -> tuple[str, list[dict[str, Any]]]:
    return _range(a, atr, HALF_AT)


def _trend(a: Analysis, atr: float) -> tuple[str, list[dict[str, Any]]]:
    return _range(a, atr, 0.0)


def _high_win(a: Analysis, atr: float) -> tuple[str, list[dict[str, Any]]]:
    s, gap, bars = a.context.s, STOP_ATR * atr, high_win.RANGES[0]
    high, low = float(s.high[-bars:].max()), float(s.low[-bars:].min())
    levels = [_level(Side.LONG, high, high - gap, high_win.TARGET), _level(Side.SHORT, low, low + gap, high_win.TARGET)]
    return f"Waiting for a close outside the last {bars} candles, or a short dip, that the scorers like.", levels


def _last_liked(a: Analysis) -> dict[str, Any] | None:
    """The newest breakout or dip, and what the two scorers said about it."""
    found = judged(a.context)
    if not found:
        return None
    i, way, family, said = max(found, key=lambda x: (x[0], x[3]))
    return {
        "ts": int(a.context.s.ts[i]) + a.context.timeframe_ms, "side": Side.LONG if way > 0 else Side.SHORT, "score": said,
        "needed": needed(family), "liked": said >= needed(family), "price": float(a.context.s.close[i]), "reasons": [],
    }  # fmt: skip


def _last_break(a: Analysis) -> dict[str, Any] | None:
    """The newest breakout and what the scorer said about it, taken or not."""
    found = breakouts(a.context)
    if not found or not found[-1].known:
        return None
    b = found[-1]
    limit = scorer.model()["threshold"]
    return {
        "ts": int(a.context.s.ts[b.index]) + a.context.timeframe_ms, "side": b.side, "score": b.score, "needed": limit,
        "liked": b.score >= limit, "price": float(a.context.s.close[b.index]), "reasons": scorer.reasons(b.numbers),
    }  # fmt: skip


def frame_votes(a: Analysis) -> dict[str, int]:
    """Which way each voting timeframe pointed when the newest candle closed: 1 up, -1 down, 0 unknown."""
    return {name: int(np.nan_to_num(v[-1])) for name, v in a.context.votes.items()}


def _squeeze(a: Analysis, atr: float) -> tuple[str, list[dict[str, Any]]]:
    v, p = a.context.v, Params()
    ranks = v.bandwidth_rank[-5:]
    if np.isnan(ranks).any() or not (ranks <= SQUEEZE_RANK).any():
        return "Waiting for a quiet spell. The market is moving too much for this idea.", []
    up, down, gap = float(v.upper[-1]), float(v.lower[-1]), p.stop_atr * atr
    levels = [_level(Side.LONG, up, up - gap, p.reward), _level(Side.SHORT, down, down + gap, p.reward)]
    return "The market is quiet. Waiting for a candle to close outside the bands.", levels


def _sweep(a: Analysis, atr: float) -> tuple[str, list[dict[str, Any]]]:
    v, p = a.context.v, Params()
    if np.isnan(v.ema_slow[-1]):
        return "It needs more candles first.", []
    up = bool(v.ema_fast[-1] > v.ema_slow[-1])
    swing, sweep, broken = ("SWING_LOW", "SWEEP_LOW", "down") if up else ("SWING_HIGH", "SWEEP_HIGH", "up")
    level: float | None = None
    for e in a.context.events:
        if e.kind == swing:
            level = e.price
        elif e.kind == sweep or (e.kind in ("BOS", "CHOCH") and e.direction == broken):
            level = None
    trend = "up" if up else "down"
    if level is None:
        return f"The trend is {trend}. Waiting for a new recent {'low' if up else 'high'} to form.", []
    side, pad = (Side.LONG, -1) if up else (Side.SHORT, 1)
    word = "dip below the recent low and close back above it" if up else "poke above the recent high and close back below it"
    return f"The trend is {trend}. Waiting for price to {word}.", [
        _level(side, level, level + pad * (0.25 * p.stop_atr + 0.25) * atr, p.reward)
    ]


WAITING = {
    "smart_breakout": _smart, "trend_follow": _trend, "high_win_rate": _high_win, "squeeze_breakout": _squeeze,
    "sweep_reversal": _sweep,
}  # fmt: skip


def plans(a: Analysis, inst: Instrument) -> list[dict[str, Any]]:
    out = []
    costs, newest = inst.costs, None
    ctx, atr = a.context, float(a.context.v.atr[-1])
    for s in STRATEGIES.values():
        if a.timeframe not in s.timeframes:
            out.append({"id": s.id, "name": s.name, "idea": s.idea, "fits": False, "timeframes": s.timeframes})
            continue
        params = s.choices[0] if len(s.choices) == 1 else Params()
        signals = s.signals(ctx, params)
        results = backtest.simulate(ctx, signals, costs, keep_open=True)
        running = results.pop() if results and results[-1].reason == "OPEN" else None
        text, levels = WAITING[s.id](a, atr) if atr > 0 else ("It needs more candles first.", [])
        fresh = signals[-1] if signals and signals[-1].index == len(ctx.s) - 1 and not running else None
        if fresh:
            text = f"It gave a {'buy' if fresh.side is Side.LONG else 'sell'} signal when the last candle closed."
            levels = [_level(fresh.side, float(ctx.s.close[-1]), fresh.stop, fresh.reward, fresh.half)]
        ts = ctx.s.ts
        rows = [
            {"side": t.side, "from": int(ts[t.entry_index]), "to": int(ts[t.exit_index]), "entry": t.entry, "exit": t.exit,
             "stop": t.stop, "r": t.r, "reason": t.reason,
             "half_ts": None if t.half_index is None else int(ts[t.half_index])}
            for t in [*results, *([running] if running else [])]
        ]  # fmt: skip
        scored = s.scored
        seen = np.flatnonzero(ctx.votes_known) if scored else np.arange(len(ts))
        if scored and newest is None:
            newest = _last_break(a)
        last = _last_liked(a) if s.id == "high_win_rate" else newest
        out.append(
            {
                "id": s.id, "name": s.name, "idea": s.idea, "fits": True, "timeframes": s.timeframes,
                "text": "In a trade now, by its own rule." if running else text, "levels": [] if running else levels,
                "signal": fresh is not None,
                "running": rows[-1] if running else None, "trades": rows[: len(results)][-SHOWN_TRADES:],
                "score": score([t.r for t in results]), "since": int(ts[seen[0]]) if len(seen) else None,
                "auto": earned(s.id, inst), "last_break": last if scored else None,
                "long_check": checked(s.id, inst),
            }
        )  # fmt: skip
    return out
