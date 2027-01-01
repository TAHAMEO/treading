"""Every percentage about results, each with one definition. Nothing is worked out from trades that do not exist.

Win rate: profitable closed trades of all closed trades. A trade that ended at exactly zero is neither won nor lost.
Profit factor: all gains divided by all losses. Without a loss there is none. Expectancy: the average result in R.
Largest fall: the biggest drop from the highest point of the account, in percent of that point.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Any

from marketmind.research import stats

FEW = 30
"""Fewer trades than this prove nothing, and the report says so."""


@dataclass(frozen=True, slots=True)
class Done:
    """One finished trade, parts sold early included."""

    net: float
    risk: float
    costs: float
    opened: int
    closed: int
    market: str
    idea: str
    session: str
    reason: str

    @property
    def r(self) -> float | None:
        return self.net / self.risk if self.risk > 0 else None


def summary(trades: Sequence[Done]) -> dict[str, Any]:
    n = len(trades)
    nets = [t.net for t in trades]
    r = [t.r for t in trades if t.r is not None]
    gains, losses = sum(x for x in nets if x > 0), -sum(x for x in nets if x < 0)
    span = stats.bootstrap_mean(r)
    won, lost = sum(x > 0 for x in nets), sum(x < 0 for x in nets)
    return {
        "trades": n, "won": won, "lost": lost, "even": n - won - lost, "few": n < FEW,
        "win_rate": 100 * won / n if n else None, "loss_rate": 100 * lost / n if n else None,
        "even_rate": 100 * (n - won - lost) / n if n else None, "net": sum(nets), "costs": sum(t.costs for t in trades),
        "profit_factor": gains / losses if losses > 0 else None, "expectancy": sum(r) / len(r) if r else None,
        "low": span[0] if span else None, "high": span[1] if span else None,
        "average_win": gains / won if won else None, "average_loss": -losses / lost if lost else None,
        "losing_run": longest_run(nets),
    }  # fmt: skip


def longest_run(nets: Sequence[float]) -> int:
    run = longest = 0
    for x in nets:
        run = run + 1 if x < 0 else 0
        longest = max(longest, run)
    return longest


def largest_fall(values: Sequence[float]) -> float | None:
    """In percent of the highest point so far."""
    top, worst = 0.0, 0.0
    for x in values:
        top = max(top, x)
        if top > 0:
            worst = max(worst, 100 * (top - x) / top)
    return worst if top > 0 else None


def growth(steps: Sequence[tuple[str, float]], start: float) -> float | None:
    """Return in percent with money in and out taken away: each stretch between two deposits counts for itself."""
    grown, base, value = 1.0, start, start
    for kind, amount in steps:
        if kind == "flow":
            grown *= value / base if base > 0 else 1.0
            value += amount
            base = value
        else:
            value += amount
    if base <= 0:
        return None if grown == 1.0 else 100 * (grown - 1)
    return 100 * (grown * value / base - 1)


def parts(trades: Sequence[Done], by: Callable[[Done], str]) -> list[dict[str, Any]]:
    """The same numbers for each market, idea or session, the best average first."""
    groups: dict[str, list[Done]] = {}
    for t in trades:
        groups.setdefault(by(t), []).append(t)
    rows = [{"name": k, **summary(v)} for k, v in groups.items()]
    return sorted(rows, key=lambda x: (-(x["expectancy"] if x["expectancy"] is not None else 0.0), x["name"]))


def change(before: float, after: float) -> dict[str, float | None]:
    """60% to 66% is 6 points, and 10% more. The two are never mixed."""
    return {"points": after - before, "relative": 100 * (after - before) / before if before else None}
