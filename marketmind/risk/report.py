"""Risk in plain numbers: what is at stake now, what a bad day could cost, and what each idea needs to stay ahead."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

import numpy as np

from marketmind.features.volatility import F, Series

GAPS = (1, 3, 5, 10)
"""Sudden moves against every open trade, in percent of the price."""
RISKS = (0.25, 0.5, 1.0, 2.0, 3.0)
MIN_SHARED = 100


@dataclass(frozen=True, slots=True)
class Position:
    market: str
    name: str
    long: bool
    units: float
    price: float
    stop: float
    at_stop: float
    """What is still lost if the stop is hit, in dollars. Zero when the stop already locks in a win."""


def moves_together(series: Mapping[str, Series], hours: int = 720) -> list[dict[str, Any]]:
    """How closely the one-hour moves of two markets follow each other: 1 is the same way always, 0 is no link."""
    out = []
    names = [k for k, s in series.items() if len(s) > 1]
    for i, a in enumerate(names):
        for b in names[i + 1 :]:
            x, y = series[a], series[b]
            shared, at, bt = np.intersect1d(x.ts[-hours:], y.ts[-hours:], return_indices=True)
            if len(shared) <= MIN_SHARED:
                continue
            p, q = np.diff(np.log(x.close[-hours:][at])), np.diff(np.log(y.close[-hours:][bt]))
            flat = p.std() == 0 or q.std() == 0
            out.append({"a": a, "b": b, "link": None if flat else float(np.corrcoef(p, q)[0, 1]), "hours": len(p)})
    return out


def bad_day(positions: list[Position], series: Mapping[str, Series]) -> float | None:
    """The loss that only 1 of 20 days exceeded, had today's trades been open on each of the last days. Stops are ignored."""
    held = [p for p in positions if p.market in series and len(series[p.market]) > 24 + MIN_SHARED]
    if not held or len(held) < len(positions):
        return None
    shared = series[held[0].market].ts
    for p in held[1:]:
        shared = np.intersect1d(shared, series[p.market].ts)
    if len(shared) < 24 + MIN_SHARED:
        return None
    total: F = np.zeros(len(shared) - 24)
    for p in held:
        s = series[p.market]
        close = s.close[np.searchsorted(s.ts, shared)]
        total += (1 if p.long else -1) * p.units * p.price * (close[24:] / close[:-24] - 1)
    return max(0.0, -float(np.quantile(total, 0.05)))


def gaps(positions: list[Position], equity: float) -> list[dict[str, Any]]:
    """Price jumps past every stop, so the stops cannot help. This is how accounts are emptied in one night."""
    out = []
    for size in GAPS:
        lost = sum(p.units * p.price * size / 100 for p in positions)
        out.append({"move_pct": size, "loss": lost, "share": lost / equity if equity > 0 else None})
    return out


def run_odds(win_rate: float, length: int, trades: int) -> float:
    """The chance of at least one run of `length` losses in a row within so many trades."""
    lose = 1 - win_rate
    # state k: the chance that the newest k trades were all losses and no full run has happened yet.
    state = np.zeros(length)
    state[0] = 1.0
    done = 0.0
    for _ in range(trades):
        done += state[-1] * lose
        state = np.concatenate(([state.sum() * win_rate], state[:-1] * lose))
    return float(done)


def needs(idea: dict[str, Any]) -> dict[str, Any]:
    """The win rate that would only break even with wins and losses of this size, beside the one that was measured."""
    win, loss = idea["average_win"], -idea["average_loss"]
    return {
        "win_rate": idea["win_rate"], "needed": loss / (win + loss), "average_win": win, "average_loss": -loss,
        "mean_r": idea["mean_r"], "low": idea["low"], "high": idea["high"], "trades": idea["trades"],
        "runs": [{"length": k, "chance": run_odds(idea["win_rate"], k, 100)} for k in (3, 5, 7, 10)],
    }  # fmt: skip


def report(
    positions: list[Position],
    equity: float,
    series: Mapping[str, Series],
    limits: list[dict[str, Any]],
    ideas: dict[str, Any],
) -> dict[str, Any]:
    stake = sum(p.at_stop for p in positions)
    worth = sum(p.units * p.price for p in positions)
    day = bad_day(positions, series)
    return {
        "equity": equity, "stake": stake, "stake_share": stake / equity if equity > 0 else None,
        "worth": worth, "leverage": worth / equity if equity > 0 else None,
        "bad_day": day, "bad_day_share": day / equity if day is not None and equity > 0 else None,
        "gaps": gaps(positions, equity), "links": moves_together(series), "limits": limits,
        "positions": [
            {"market": p.market, "name": p.name, "side": "long" if p.long else "short", "worth": p.units * p.price,
             "at_stop": p.at_stop, "share": p.at_stop / equity if equity > 0 else None}
            for p in positions
        ],
        "ideas": {k: needs(v) for k, v in ideas.items()},
    }  # fmt: skip
