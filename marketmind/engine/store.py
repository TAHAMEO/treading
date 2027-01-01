"""The owner's database. Only the command processor writes to it."""

from __future__ import annotations

import sqlite3
from pathlib import Path

from marketmind.core.settings import Settings
from marketmind.ledger import ledger

SCHEMA = (
    ledger.SCHEMA
    + """
CREATE TABLE IF NOT EXISTS settings(id INTEGER PRIMARY KEY CHECK(id = 1), body TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS commands(
  id TEXT PRIMARY KEY, ts INTEGER NOT NULL, type TEXT NOT NULL, payload TEXT NOT NULL,
  ok INTEGER NOT NULL, result TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS trades(
  id INTEGER PRIMARY KEY AUTOINCREMENT, ledger TEXT NOT NULL, symbol TEXT NOT NULL, strategy TEXT NOT NULL,
  timeframe TEXT NOT NULL, side TEXT NOT NULL, volume TEXT NOT NULL, units TEXT NOT NULL, entry TEXT NOT NULL,
  stop TEXT NOT NULL, target TEXT NOT NULL, risk TEXT NOT NULL, opened_ts INTEGER NOT NULL,
  checked_ts INTEGER NOT NULL,
  expires_ts INTEGER NOT NULL, status TEXT NOT NULL, exit TEXT, closed_ts INTEGER, exit_reason TEXT,
  gross TEXT, costs TEXT,
  note TEXT NOT NULL DEFAULT '', reason TEXT NOT NULL, evidence TEXT NOT NULL,
  trail REAL NOT NULL DEFAULT 0, best TEXT NOT NULL DEFAULT '', moved_ts INTEGER NOT NULL DEFAULT 0,
  half TEXT NOT NULL DEFAULT '', half_ts INTEGER NOT NULL DEFAULT 0, banked_gross TEXT NOT NULL DEFAULT '0',
  banked_costs TEXT NOT NULL DEFAULT '0', open_risk TEXT NOT NULL DEFAULT '', score REAL);
CREATE TABLE IF NOT EXISTS events(id INTEGER PRIMARY KEY AUTOINCREMENT, ts INTEGER NOT NULL, name TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS alerts(
  id INTEGER PRIMARY KEY AUTOINCREMENT, symbol TEXT NOT NULL, above INTEGER NOT NULL, price TEXT NOT NULL,
  created_ts INTEGER NOT NULL, fired_ts INTEGER);
CREATE TABLE IF NOT EXISTS own_trades(
  id TEXT PRIMARY KEY, opened INTEGER, closed INTEGER NOT NULL, symbol TEXT NOT NULL, side TEXT NOT NULL, size REAL,
  entry REAL, exit REAL, stop REAL, net REAL NOT NULL);
CREATE TABLE IF NOT EXISTS research(
  id INTEGER PRIMARY KEY AUTOINCREMENT, ts INTEGER NOT NULL, symbol TEXT NOT NULL, strategy TEXT NOT NULL,
  timeframe TEXT NOT NULL, cost_profile TEXT NOT NULL, fingerprint TEXT NOT NULL, body TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS trials(id INTEGER PRIMARY KEY AUTOINCREMENT, key TEXT NOT NULL UNIQUE, sharpe REAL NOT NULL);
"""
)


def connect(path: Path | str) -> sqlite3.Connection:
    db = sqlite3.connect(path, isolation_level=None, check_same_thread=False)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA journal_mode=WAL")
    db.execute("PRAGMA synchronous=FULL")
    db.execute("PRAGMA busy_timeout=5000")
    if db.execute("PRAGMA quick_check").fetchone()[0] != "ok":
        raise RuntimeError("The records file is damaged. Restore data/marketmind.db from a backup.")
    db.executescript(SCHEMA)
    # Records made by older versions have no columns for a moving stop (1.x) or an early half (2.0) yet.
    have = {r["name"] for r in db.execute("PRAGMA table_info(trades)")}
    for name, kind in (
        ("trail", "REAL NOT NULL DEFAULT 0"),
        ("best", "TEXT NOT NULL DEFAULT ''"),
        ("moved_ts", "INTEGER NOT NULL DEFAULT 0"),
        ("half", "TEXT NOT NULL DEFAULT ''"),
        ("half_ts", "INTEGER NOT NULL DEFAULT 0"),
        ("banked_gross", "TEXT NOT NULL DEFAULT '0'"),
        ("banked_costs", "TEXT NOT NULL DEFAULT '0'"),
        ("open_risk", "TEXT NOT NULL DEFAULT ''"),
        ("score", "REAL"),
    ):
        if name not in have:
            db.execute(f"ALTER TABLE trades ADD COLUMN {name} {kind}")
    return db


def load_settings(db: sqlite3.Connection) -> Settings:
    row = db.execute("SELECT body FROM settings WHERE id = 1").fetchone()
    return Settings.model_validate_json(row[0]) if row else Settings()


def save_settings(db: sqlite3.Connection, settings: Settings) -> None:
    db.execute("INSERT OR REPLACE INTO settings VALUES (1, ?)", (settings.model_dump_json(),))
