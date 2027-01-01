"""The forecast record. Each one is written down before its time is over, never changed, and marked afterwards.

The database itself refuses to change or remove a forecast: only the outcome may be added, once.
"""

from __future__ import annotations

import math
import sqlite3
from collections.abc import Iterable, Mapping, Sequence
from typing import Any

import numpy as np

from marketmind.research.prediction import HOUR

SCHEMA = """
CREATE TABLE IF NOT EXISTS forecasts(
  id INTEGER PRIMARY KEY AUTOINCREMENT, model TEXT NOT NULL, symbol TEXT NOT NULL, hours INTEGER NOT NULL,
  made_ts INTEGER NOT NULL, issued_ts INTEGER NOT NULL, until_ts INTEGER NOT NULL, state TEXT NOT NULL, why TEXT NOT NULL,
  price REAL, low REAL, half_low REAL, mid REAL, half_high REAL, high REAL, up REAL, flat REAL, down REAL, band REAL,
  end REAL, marked_ts INTEGER, UNIQUE(symbol, hours, made_ts, model));
CREATE INDEX IF NOT EXISTS forecasts_state ON forecasts(state, until_ts);
CREATE TRIGGER IF NOT EXISTS forecasts_no_change BEFORE UPDATE ON forecasts WHEN OLD.state != 'WAITING'
  OR (NEW.model, NEW.symbol, NEW.hours, NEW.made_ts, NEW.issued_ts, NEW.until_ts, NEW.price, NEW.low, NEW.half_low, NEW.mid,
      NEW.half_high, NEW.high, NEW.up, NEW.flat, NEW.down, NEW.band) IS NOT
     (OLD.model, OLD.symbol, OLD.hours, OLD.made_ts, OLD.issued_ts, OLD.until_ts, OLD.price, OLD.low, OLD.half_low, OLD.mid,
      OLD.half_high, OLD.high, OLD.up, OLD.flat, OLD.down, OLD.band)
  BEGIN SELECT RAISE(ABORT, 'a forecast is never changed'); END;
CREATE TRIGGER IF NOT EXISTS forecasts_no_delete BEFORE DELETE ON forecasts
  BEGIN SELECT RAISE(ABORT, 'a forecast is never removed'); END;
"""
WAITING, DONE, NO_PRICE, DECLINED = "WAITING", "DONE", "NO_PRICE", "DECLINED"
LATEST_MS = 10 * 60_000
"""A forecast written down later than this after its candle closed would know too much, so it is not made at all."""
GIVE_UP_MS = 3 * 86_400_000
NUMBERS = ("price", "low", "half_low", "mid", "half_high", "high", "up", "flat", "down", "band")
KINDS = ("down", "flat", "up")
LEAST = 30
"""Below this many separate moments no share is shown as a result."""


def issue(db: sqlite3.Connection, model: str, symbol: str, lines: Iterable[Mapping[str, Any]], now: int) -> int:
    """Writes new forecasts down. One that is already there stays as it is."""
    rows = [
        (model, symbol, x["hours"], x["made_ts"], now, x["until_ts"], WAITING, "", *(x[k] for k in NUMBERS))
        for x in lines
        if 0 <= now - x["made_ts"] <= LATEST_MS
    ]
    before = db.total_changes
    db.executemany(
        "INSERT OR IGNORE INTO forecasts(model, symbol, hours, made_ts, issued_ts, until_ts, state, why, price, low, "
        "half_low, mid, half_high, high, up, flat, down, band) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        rows,
    )
    return db.total_changes - before


def decline(db: sqlite3.Connection, model: str, symbol: str, made_ts: int, hours: Sequence[int], why: str, now: int) -> None:
    """The model said nothing at this moment. That is counted too."""
    db.executemany(
        "INSERT OR IGNORE INTO forecasts(model, symbol, hours, made_ts, issued_ts, until_ts, state, why) "
        "VALUES (?,?,?,?,?,?,?,?)",
        [(model, symbol, h, made_ts, now, made_ts + h * HOUR, DECLINED, why) for h in hours],
    )


def mark(db: sqlite3.Connection, symbol: str, closes: Mapping[int, float], now: int) -> int:
    """Adds what really happened to every forecast of a market whose time is over. `closes` holds prices by closing time."""
    due = db.execute(
        "SELECT id, until_ts FROM forecasts WHERE state = ? AND symbol = ? AND until_ts <= ?", (WAITING, symbol, now)
    ).fetchall()
    done = 0
    for r in due:
        end = closes.get(r["until_ts"])
        if end is not None:
            db.execute("UPDATE forecasts SET state=?, end=?, marked_ts=? WHERE id=?", (DONE, end, now, r["id"]))
            done += 1
        elif now - r["until_ts"] > GIVE_UP_MS:
            db.execute(
                "UPDATE forecasts SET state=?, why=?, marked_ts=? WHERE id=?",
                (NO_PRICE, "There was no price at that moment.", now, r["id"]),
            )
    return done


def outcome(r: Mapping[str, Any]) -> int:
    """0 down, 1 flat, 2 up."""
    move = math.log(r["end"] / r["price"])
    return 2 if move > r["band"] else 0 if move < -r["band"] else 1


def apart(rows: Sequence[Mapping[str, Any]]) -> int:
    """How many of them do not overlap in time. A 24-hour forecast made every hour is not 24 different tests."""
    count = 0
    free: dict[str, int] = {}
    for r in sorted(rows, key=lambda r: r["made_ts"]):
        if r["made_ts"] >= free.get(r["symbol"], 0):
            count += 1
            free[r["symbol"]] = r["until_ts"]
    return count


def marks(rows: Sequence[Mapping[str, Any]], usual: Sequence[float]) -> dict[str, Any]:
    """Everything that can be said about finished forecasts. `usual` are the past shares of down, flat and up."""
    done = [r for r in rows if r["state"] == DONE]
    out: dict[str, Any] = {"done": len(done), "separate": apart(done), "enough": False}
    if not done:
        return out
    said = np.array([[r[k] for k in KINDS] for r in done], dtype=np.float64)
    came = np.array([outcome(r) for r in done])
    real = np.eye(3)[came]
    fixed = np.tile(np.array(usual, dtype=np.float64), (len(done), 1))
    price, end, low, high, half_low, half_high, mid = (
        np.array([r[k] for r in done], dtype=np.float64)
        for k in ("price", "end", "low", "high", "half_low", "half_high", "mid")
    )
    pick = said.argmax(axis=1)
    bands = []
    for a, b in ((0.0, 0.3), (0.3, 0.4), (0.4, 0.5), (0.5, 1.01)):
        inside = (said >= a) & (said < b)
        n = int(inside.sum())
        bands.append({"from": a, "to": min(b, 1.0), "said": float(said[inside].mean()) if n else None,
                      "came": float(real[inside].mean()) if n else None, "count": n})  # fmt: skip
    return {
        **out, "enough": out["separate"] >= LEAST,
        "right": float((pick == came).mean()), "usual_right": float((came == int(np.argmax(usual))).mean()),
        "balanced": float(np.mean([(pick[came == k] == k).mean() for k in range(3) if (came == k).any()])),
        "log_loss": _log_loss(said, came), "usual_log_loss": _log_loss(fixed, came),
        "brier": float(((said - real) ** 2).sum(axis=1).mean()),
        "usual_brier": float(((fixed - real) ** 2).sum(axis=1).mean()),
        "inside": float(((end >= low) & (end <= high)).mean()),
        "inside_half": float(((end >= half_low) & (end <= half_high)).mean()),
        "width": float(((high - low) / price).mean()), "range_score": float(_range_score(price, end, low, high).mean()),
        "pinball": float(np.mean([_pinball(q, x / price, end / price) for q, x in ((0.1, low), (0.5, mid), (0.9, high))])),
        "error": float((np.abs(end - mid) / price).mean()), "median_error": float(np.median(np.abs(end - mid) / price)),
        "table": [[int(((pick == a) & (came == b)).sum()) for b in range(3)] for a in range(3)], "bands": bands,
    }  # fmt: skip


def _log_loss(said: Any, came: Any) -> float:
    return float(-np.log(np.clip(said[np.arange(len(came)), came], 1e-9, 1)).mean())


def _range_score(price: Any, end: Any, low: Any, high: Any) -> Any:
    """Width of the 80% range plus ten times every miss, as a share of the price. Small is good."""
    return ((high - low) + 10 * np.maximum(low - end, 0) + 10 * np.maximum(end - high, 0)) / price


def _pinball(q: float, guess: Any, came: Any) -> float:
    return float(np.maximum(q * (came - guess), (q - 1) * (came - guess)).mean())


def read(
    db: sqlite3.Connection, where: str = "1=1", values: Sequence[Any] = (), limit: int = 200_000
) -> list[dict[str, Any]]:
    sql = f"SELECT * FROM forecasts WHERE {where} ORDER BY made_ts DESC, hours, id LIMIT ?"  # noqa: S608  # nosec B608
    return [dict(r) for r in db.execute(sql, (*values, limit))]


def duel(rows: Sequence[Mapping[str, Any]], champion: str, challenger: str, since: int) -> dict[str, Any]:
    """The two models on exactly the same moments. Above zero means the challenger was closer to what happened."""
    sides: dict[tuple[Any, ...], dict[str, Mapping[str, Any]]] = {}
    for r in rows:
        if r["state"] == DONE and r["made_ts"] >= since and r["model"] in (champion, challenger):
            sides.setdefault((r["symbol"], r["hours"], r["made_ts"]), {})[r["model"]] = r
    both = [x for x in sides.values() if len(x) == 2]
    out: dict[str, Any] = {
        "moments": len(both),
        "separate": 0,
        "days": 0,
        "lead": None,
        "low": None,
        "high": None,
        "ready": False,
    }
    if not both:
        return out
    day = np.array([x[champion]["made_ts"] // (24 * HOUR) for x in both])
    gain = np.array([math.log(_said(x[challenger]) / _said(x[champion])) for x in both])
    out["separate"] = min(
        apart([x[champion] for x in both if x[champion]["hours"] == h]) for h in {x[champion]["hours"] for x in both}
    )
    days = np.unique(day)
    out["days"], out["lead"] = int(days[-1] - days[0]) + 1, float(gain.mean())
    if len(days) >= 10:
        # Whole days are drawn, because forecasts of one day share the same moves.
        parts = np.array([(gain[day == d].sum(), (day == d).sum()) for d in days])
        draw = parts[np.random.default_rng(1).integers(0, len(parts), (2000, len(parts)))].sum(axis=1)
        out["low"], out["high"] = (float(v) for v in np.quantile(draw[:, 0] / draw[:, 1], (0.025, 0.975)))
    return out


def _said(r: Mapping[str, Any]) -> float:
    return max(float(r[KINDS[outcome(r)]]), 1e-9)
