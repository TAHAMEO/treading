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
from marketmind.strategy import score as scorer
from marketmind.strategy.signals import HALF_AT, RANGE_BARS, STOP_ATR, STRATEGIES, Params, breakouts

LONG_CHECK = Path(backtest.__file__).with_name("long_check.json")
SHOWN_TRADES = 60


@cache
def long_check() -> dict[str, Any]:
    result: dict[str, Any] = json.loads(LONG_CHECK.read_text(encoding="utf-8"))
    return result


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
    """Whether the long check left the idea ahead even at the low end of its range, and ahead at this market's costs."""
    found = long_check()["ideas"][strategy]
    return bool(found["all"]["low"] > 0 and found["groups"][market_group(inst)]["mean_r"] > 0)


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


WAITING = {"smart_breakout": _smart, "trend_follow": _trend, "squeeze_breakout": _squeeze, "sweep_reversal": _sweep}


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
        judged = np.flatnonzero(ctx.votes_known) if scored else np.arange(len(ts))
        if scored and newest is None:
            newest = _last_break(a)
        out.append(
            {
                "id": s.id, "name": s.name, "idea": s.idea, "fits": True, "timeframes": s.timeframes,
                "text": "In a trade now, by its own rule." if running else text, "levels": [] if running else levels,
                "signal": fresh is not None,
                "running": rows[-1] if running else None, "trades": rows[: len(results)][-SHOWN_TRADES:],
                "score": score([t.r for t in results]), "since": int(ts[judged[0]]) if len(judged) else None,
                "auto": earned(s.id, inst), "last_break": newest if scored else None,
                "long_check": checked(s.id, inst),
            }
        )  # fmt: skip
    return out
