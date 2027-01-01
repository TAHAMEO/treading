"""The list of forecast models: one speaks (the champion), one only runs beside it (the challenger), and every change is kept.

Nothing promotes itself. The owner promotes a challenger, and only after it was closer than the champion for long enough.
"""

from __future__ import annotations

import hashlib
import json
import sqlite3
from functools import cache
from typing import Any

from marketmind.research import three_way

SCHEMA = """
CREATE TABLE IF NOT EXISTS models(
  id TEXT PRIMARY KEY, made_ts INTEGER NOT NULL, state TEXT NOT NULL, hash TEXT NOT NULL, about TEXT NOT NULL,
  body TEXT NOT NULL DEFAULT '', since_ts INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS model_moves(
  id INTEGER PRIMARY KEY AUTOINCREMENT, ts INTEGER NOT NULL, model TEXT NOT NULL, what TEXT NOT NULL, why TEXT NOT NULL);
"""
CHAMPION, CHALLENGER, WAITING, RETIRED = "CHAMPION", "CHALLENGER", "WAITING", "RETIRED"
NEED_DAYS, NEED_MOMENTS = 90, 200


class RegistryError(ValueError):
    """The message is safe to show."""


def digest(body: str) -> str:
    return hashlib.sha256(body.encode()).hexdigest()[:16]


@cache
def _bundled_hash() -> str:
    return digest(three_way.FILE.read_text(encoding="utf-8"))


def begin(db: sqlite3.Connection, now: int) -> None:
    """Puts the models that come with the app on the list, once."""
    for name, state in ((three_way.TABLE, CHAMPION), (three_way.TREES, CHALLENGER)):
        db.execute(
            "INSERT OR IGNORE INTO models(id, made_ts, state, hash, about, since_ts) VALUES (?,?,?,?,?,?)",
            (name, now, state, _bundled_hash(), json.dumps(three_way.model()["about"][name]), now),
        )


def one(db: sqlite3.Connection, state: str) -> str | None:
    row = db.execute("SELECT id FROM models WHERE state = ? ORDER BY made_ts LIMIT 1", (state,)).fetchone()
    return None if row is None else str(row[0])


def body_of(db: sqlite3.Connection, model: str) -> dict[str, Any] | None:
    """The learned numbers of a model made on this computer. Models that come with the app have none here."""
    row = db.execute("SELECT body, hash FROM models WHERE id = ?", (model,)).fetchone()
    if row is None or not row["body"]:
        return None
    if digest(row["body"]) != row["hash"]:
        raise RegistryError("The stored model was changed outside the app, so it is not used.")
    found: dict[str, Any] = json.loads(row["body"])
    return found


def add(db: sqlite3.Connection, name: str, body: dict[str, Any], about: dict[str, Any], now: int) -> None:
    """A model made on this computer. It waits its turn: only one challenger is judged at a time."""
    text = json.dumps(body, separators=(",", ":"))
    state = WAITING if one(db, CHALLENGER) else CHALLENGER
    db.execute("INSERT INTO models VALUES (?,?,?,?,?,?,?)", (name, now, state, digest(text), json.dumps(about), text, now))
    _moved(db, now, name, f"Made here, {state.lower()}.", "Monthly learning")


def _moved(db: sqlite3.Connection, now: int, model: str, what: str, why: str) -> None:
    db.execute("INSERT INTO model_moves(ts, model, what, why) VALUES (?,?,?,?)", (now, model, what, why))


def _set(db: sqlite3.Connection, model: str, state: str, now: int) -> None:
    db.execute("UPDATE models SET state = ?, since_ts = ? WHERE id = ?", (state, now, model))


def _next_challenger(db: sqlite3.Connection, now: int) -> None:
    waiting = one(db, WAITING)
    if waiting:
        _set(db, waiting, CHALLENGER, now)
        _moved(db, now, waiting, "Became the challenger.", "Its turn. Its test starts now, from zero.")


def promote(db: sqlite3.Connection, model: str, ready: bool, now: int) -> None:
    """The old champion stays on the list, so one click brings it back."""
    if one(db, CHALLENGER) != model:
        raise RegistryError("Only the challenger that is being tested now can be promoted.")
    if not ready:
        raise RegistryError(
            f"Not proven yet. It needs {NEED_DAYS} days and {NEED_MOMENTS} separate moments beside the champion, "
            "and a clear lead."
        )
    old = one(db, CHAMPION)
    if old:
        _set(db, old, RETIRED, now)
    _set(db, model, CHAMPION, now)
    _moved(db, now, model, "Became the champion.", "Promoted by the owner after the forward test.")
    _next_challenger(db, now)


def drop_challenger(db: sqlite3.Connection, now: int) -> None:
    model = one(db, CHALLENGER)
    if model is None:
        raise RegistryError("No challenger is being tested.")
    _set(db, model, RETIRED, now)
    _moved(db, now, model, "Stopped being tested.", "Chosen by the owner.")
    _next_challenger(db, now)


def go_back(db: sqlite3.Connection, now: int) -> str:
    """One click back: the champion from before the newest promotion, or the model that came with the app."""
    now_on = one(db, CHAMPION)
    rows = db.execute("SELECT model FROM model_moves WHERE what = 'Became the champion.' ORDER BY id DESC").fetchall()
    earlier = [r[0] for r in rows if r[0] != now_on]
    back = earlier[0] if earlier else three_way.TABLE
    if back == now_on:
        raise RegistryError("The model that came with the app is already in use.")
    if now_on:
        _set(db, now_on, RETIRED, now)
    _set(db, back, CHAMPION, now)
    _moved(db, now, back, "Became the champion.", "Brought back by the owner.")
    return back


def listed(db: sqlite3.Connection) -> dict[str, Any]:
    models = [
        {**{k: r[k] for k in ("id", "made_ts", "state", "hash", "since_ts")}, "about": json.loads(r["about"])}
        for r in db.execute("SELECT * FROM models ORDER BY made_ts, id")
    ]
    return {"models": models, "moves": [dict(r) for r in db.execute("SELECT * FROM model_moves ORDER BY id DESC LIMIT 20")]}
