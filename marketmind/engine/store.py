"""The owner's database. Only the command processor writes to it."""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path

from marketmind.core.settings import Settings
from marketmind.engine import backup, forecasts, keeper, registry, shadow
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
  banked_costs TEXT NOT NULL DEFAULT '0', open_risk TEXT NOT NULL DEFAULT '', score REAL,
  tags TEXT NOT NULL DEFAULT '', model TEXT NOT NULL DEFAULT '');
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
CREATE TABLE IF NOT EXISTS challenges(
  id INTEGER PRIMARY KEY AUTOINCREMENT, started_ts INTEGER NOT NULL, ended_ts INTEGER, start TEXT NOT NULL,
  goal TEXT NOT NULL, final TEXT, ending TEXT);
CREATE TABLE IF NOT EXISTS pictures(trade_id INTEGER PRIMARY KEY, kind TEXT NOT NULL, body BLOB NOT NULL);
"""
    + forecasts.SCHEMA
    + shadow.SCHEMA
    + registry.SCHEMA
    + keeper.SCHEMA
)
VERSION = 5
"""Goes up when the form of the records changes. Kept inside the file, so an older app can never misread a newer file."""


def connect(path: Path | str) -> sqlite3.Connection:
    db = sqlite3.connect(path, isolation_level=None, check_same_thread=False)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA journal_mode=WAL")
    db.execute("PRAGMA synchronous=FULL")
    db.execute("PRAGMA busy_timeout=5000")
    if db.execute("PRAGMA quick_check").fetchone()[0] != "ok":
        raise RuntimeError("The records file is damaged. Put a backup back with: marketmind restore")
    made_by = db.execute("PRAGMA user_version").fetchone()[0]
    if made_by > VERSION:
        raise RuntimeError("These records were made by a newer MarketMind. Start that version, or put an older backup back.")
    used = db.execute("SELECT 1 FROM sqlite_master WHERE name = 'settings'").fetchone()
    if made_by < VERSION and used and isinstance(path, Path):
        # The way back: a copy in the old form, made before anything is changed.
        backup.save(path, backup.folder_of(path.parent) / f"before-version-{VERSION}.db")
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
        ("tags", "TEXT NOT NULL DEFAULT ''"),
        ("model", "TEXT NOT NULL DEFAULT ''"),
    ):
        if name not in have:
            db.execute(f"ALTER TABLE trades ADD COLUMN {name} {kind}")
    db.execute(f"PRAGMA user_version = {VERSION}")
    return db


def reader(path: Path) -> sqlite3.Connection:
    """A second connection that can only read, for long sums beside the screen."""
    db = sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True, check_same_thread=False)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA busy_timeout=5000")
    return db


def load_settings(db: sqlite3.Connection) -> Settings:
    """An owner from before version 5 has used the app already and is not asked the first questions again."""
    row = db.execute("SELECT body FROM settings WHERE id = 1").fetchone()
    if row is None:
        return Settings()
    kept = {k: v for k, v in json.loads(row[0]).items() if k in Settings.model_fields}
    return Settings.model_validate({"setup_done": True, **kept})


def save_settings(db: sqlite3.Connection, settings: Settings) -> None:
    db.execute("INSERT OR REPLACE INTO settings VALUES (1, ?)", (settings.model_dump_json(),))
