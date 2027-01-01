"""What would have happened: every signal of every idea is followed to its end, also the ones nobody took.

So taken trades can be compared with skipped ones, and a stricter version of an idea can be tested without touching the app.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Mapping, Sequence
from typing import Any

import numpy as np

from marketmind.core.instruments import CostModel
from marketmind.core.types import Setup, Side
from marketmind.research import backtest, stats
from marketmind.strategy.high_win import straightness
from marketmind.strategy.score import calm_rank
from marketmind.strategy.signals import Context, Signal

SCHEMA = """
CREATE TABLE IF NOT EXISTS signals(
  id TEXT PRIMARY KEY, symbol TEXT NOT NULL, timeframe TEXT NOT NULL, strategy TEXT NOT NULL, side TEXT NOT NULL,
  ts INTEGER NOT NULL, entry REAL NOT NULL, stop REAL NOT NULL, reward REAL NOT NULL, trail REAL NOT NULL, half REAL NOT NULL,
  score REAL, market TEXT NOT NULL, costs TEXT NOT NULL, blocker TEXT NOT NULL, blocker_text TEXT NOT NULL,
  state TEXT NOT NULL, r REAL, exit_ts INTEGER, exit_reason TEXT);
CREATE INDEX IF NOT EXISTS signals_state ON signals(state);
CREATE TRIGGER IF NOT EXISTS signals_no_change BEFORE UPDATE ON signals WHEN OLD.state != 'WAITING'
  OR (NEW.id, NEW.symbol, NEW.timeframe, NEW.strategy, NEW.side, NEW.ts, NEW.entry, NEW.stop, NEW.reward, NEW.trail, NEW.half,
      NEW.score, NEW.market, NEW.costs, NEW.blocker) IS NOT
     (OLD.id, OLD.symbol, OLD.timeframe, OLD.strategy, OLD.side, OLD.ts, OLD.entry, OLD.stop, OLD.reward, OLD.trail, OLD.half,
      OLD.score, OLD.market, OLD.costs, OLD.blocker)
  BEGIN SELECT RAISE(ABORT, 'a signal is never changed'); END;
CREATE TRIGGER IF NOT EXISTS signals_no_delete BEFORE DELETE ON signals
  BEGIN SELECT RAISE(ABORT, 'a signal is never removed'); END;
"""
WAITING, DONE, LOST, TOO_DEAR = "WAITING", "DONE", "LOST", "TOO_DEAR"
STRESSED, TREND, BREAKOUT, RANGE, UNKNOWN = "stressed", "trend", "breakout", "range", "unknown"
STRAIGHT_LOW, STRAIGHT_HIGH, NARROW, WILD = 0.1948, 0.3020, 3.639, 0.95
"""Learned from gold before 2019 and Bitcoin and Ether before 2022 (docs/plan/PLAN_5.md, L6)."""
BACK = 260
"""Candles needed to tell the state."""
NEED_DAYS, NEED_TRADES, NEED_FACTOR, MOST_DROP = 90, 200, 1.2, 8.0


def market_now(ctx: Context) -> str:
    """What kind of market the newest closed candle stands in: a trend, a narrow range before a break, sideways, or wild."""
    close, atr, v = ctx.s.close[-BACK:], ctx.v.atr[-BACK:], ctx.v
    if len(close) < BACK or not atr[-2] > 0:
        return UNKNOWN
    wide = float((v.donchian_upper[-2] - v.donchian_lower[-2]) / atr[-2])
    return _state(float(straightness(close, 40)[-1]), float(calm_rank(atr, close)[-1]), wide)


def _state(straight: float, wild: float, wide: float) -> str:
    if not np.isfinite([straight, wild, wide]).all():
        return UNKNOWN
    if wild >= WILD:
        return STRESSED
    if straight >= STRAIGHT_HIGH:
        return TREND
    if wide <= NARROW:
        return BREAKOUT
    return RANGE if straight <= STRAIGHT_LOW else UNKNOWN


def write(db: sqlite3.Connection, s: Setup, reward: float, market: str, costs: str, blocker: tuple[str, str]) -> None:
    db.execute(
        "INSERT OR IGNORE INTO signals(id, symbol, timeframe, strategy, side, ts, entry, stop, reward, trail, half, score, "
        "market, costs, blocker, blocker_text, state) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        (s.id, s.symbol, s.timeframe, s.strategy, s.side.value, s.created_ts, s.entry, s.stop, reward, s.trail, s.half,
         s.score, market, costs, *blocker, WAITING),
    )  # fmt: skip


def follow(db: sqlite3.Connection, symbol: str, timeframe: str, ctx: Context, costs: CostModel) -> int:
    """Runs after a candle closed: finishes every waiting signal of this chart whose trade is over by now."""
    rows = db.execute(
        "SELECT * FROM signals WHERE state = ? AND symbol = ? AND timeframe = ?", (WAITING, symbol, timeframe)
    ).fetchall()
    ends = ctx.s.ts + ctx.timeframe_ms
    done = 0
    for r in rows:
        k = int(np.searchsorted(ends, r["ts"]))
        if k >= len(ends):
            continue
        if ends[k] != r["ts"]:
            _finish(db, r["id"], LOST, None, None, "The candles of that time are no longer here.")
            continue
        if k + 1 >= len(ends):
            continue
        sig = Signal(k, Side(r["side"]), r["stop"], r["reward"], "", r["trail"], r["half"])
        found = backtest.simulate(ctx, [sig], costs, keep_open=True)
        if not found:
            _finish(db, r["id"], TOO_DEAR, None, None, "Costs were too large for its stop.")
        elif found[0].reason != "OPEN":
            _finish(db, r["id"], DONE, found[0].r, int(ends[found[0].exit_index]), found[0].reason)
            done += 1
    return done


def _finish(db: sqlite3.Connection, name: str, state: str, r: float | None, ts: int | None, why: str) -> None:
    db.execute("UPDATE signals SET state=?, r=?, exit_ts=?, exit_reason=? WHERE id=?", (state, r, ts, why, name))


def one_by_one(rows: Sequence[Mapping[str, Any]]) -> list[Mapping[str, Any]]:
    """As the app trades: one trade per market at a time, whatever the candle length."""
    out, free = [], dict[str, int]()
    for r in sorted(rows, key=lambda r: (r["ts"], r["id"])):
        if r["ts"] >= free.get(r["symbol"], 0):
            out.append(r)
            free[r["symbol"]] = r["exit_ts"]
    return out


def compare(db: sqlite3.Connection, now: int) -> dict[str, Any]:
    """Smart breakout as it is (the champion) beside the same idea that stays out of sideways markets (the challenger)."""
    rows = [dict(r) for r in db.execute("SELECT * FROM signals WHERE strategy='smart_breakout' AND state='DONE' ORDER BY ts")]
    first = db.execute("SELECT MIN(ts) FROM signals WHERE strategy='smart_breakout'").fetchone()[0]
    days = 0.0 if first is None else (now - first) / 86_400_000
    plain, strict = one_by_one(rows), one_by_one([r for r in rows if r["market"] != RANGE])
    a, b = _numbers(plain), _numbers(strict)
    lead = _lead(plain, strict, int(days) + 1, first or 0)
    clear = lead is not None and lead[0] > 0 and b["low"] is not None and b["low"] > 0
    good = (b["factor"] or 0) >= NEED_FACTOR and b["drop"] * 0.25 <= MOST_DROP
    return {
        "days": days, "need_days": NEED_DAYS, "need_trades": NEED_TRADES, "champion": a, "challenger": b,
        "lead_low": lead[0] if lead else None, "lead_high": lead[1] if lead else None,
        "ready": bool(days >= NEED_DAYS and min(a["trades"], b["trades"]) >= NEED_TRADES and clear and good),
    }  # fmt: skip


def _numbers(rows: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    r = [float(x["r"]) for x in rows]
    gains, losses = sum(x for x in r if x > 0), -sum(x for x in r if x < 0)
    span = stats.bootstrap_mean(r)
    return {
        "trades": len(r), "win_rate": sum(x > 0 for x in r) / len(r) if r else None, "mean_r": sum(r) / len(r) if r else None,
        "low": span[0] if span else None, "high": span[1] if span else None, "factor": gains / losses if losses else None,
        "drop": stats.worst_drop(r),
    }  # fmt: skip


def _lead(
    plain: Sequence[Mapping[str, Any]], strict: Sequence[Mapping[str, Any]], days: int, first: int
) -> tuple[float, float] | None:
    """The difference per day, days without a trade included, with its likely range."""
    if days < 20:
        return None
    x = np.zeros(days)
    for sign, rows in ((-1, plain), (1, strict)):
        for r in rows:
            x[min((r["exit_ts"] - first) // 86_400_000, days - 1)] += sign * r["r"]
    return stats.bootstrap_mean(x.tolist(), block=5)


def skipped(db: sqlite3.Connection) -> list[dict[str, Any]]:
    """For each reason to wait: how the trades would have ended."""
    rows = db.execute(
        "SELECT blocker, MAX(blocker_text) AS text, COUNT(*) AS seen, SUM(state = 'DONE') AS done, AVG(r) AS mean_r, "
        "AVG(CASE WHEN state = 'DONE' THEN r > 0 END) AS win_rate FROM signals GROUP BY blocker ORDER BY seen DESC"
    )
    return [dict(r) for r in rows]
