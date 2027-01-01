"""Copies of the owner's records: made by itself, checked after writing, and put back when asked.

A copy is never put back while the app runs. It is checked, laid ready, and takes the place of the records at the next start.
"""

from __future__ import annotations

import os
import sqlite3
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.scrypt import Scrypt

MAIN = "marketmind.db"
READY = "restore-next.db"
KEEP = 14
MAGIC = b"MARKETMIND-BACKUP-1\n"
"""The first bytes of a locked copy."""
SALT, NONCE = 16, 12


class BackupError(ValueError):
    """The message is safe to show."""


def folder_of(data: Path) -> Path:
    place = data / "backups"
    place.mkdir(parents=True, exist_ok=True)
    return place


def look(path: Path) -> dict[str, Any]:
    """What is inside a copy. Refuses anything that is not a whole and healthy set of MarketMind records."""
    try:
        db = sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True)
    except sqlite3.Error as error:
        raise BackupError("This file could not be opened.") from error
    try:
        whole = db.execute("PRAGMA quick_check").fetchone()[0] == "ok"
        tables = {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
        if not whole or not {"ledger", "trades", "settings", "commands"} <= tables:
            raise BackupError("This file does not hold healthy MarketMind records.")
        version = db.execute("PRAGMA user_version").fetchone()[0]
        count = {t: db.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] for t in ("ledger", "trades")}  # noqa: S608  # nosec B608
    except sqlite3.Error as error:
        raise BackupError("This file is not a set of MarketMind records, or it is damaged.") from error
    finally:
        db.close()
    return {"version": version, **count}


def save(source: Path, target: Path) -> dict[str, Any]:
    """A copy of records that may be in use. It only gets its name after it was checked."""
    part = target.with_name(target.name + ".part")
    part.unlink(missing_ok=True)
    here = sqlite3.connect(source)
    there = sqlite3.connect(part)
    try:
        here.backup(there)
        there.execute("PRAGMA journal_mode=DELETE")
    finally:
        there.close()
        here.close()
    found = look(part)
    os.replace(part, target)
    return found


def daily(data: Path, now: int) -> Path:
    """Today's copy. The newest fourteen daily ones stay. Copies made for another reason are never removed."""
    place = folder_of(data)
    target = place / f"daily-{datetime.fromtimestamp(now / 1000, UTC):%Y-%m-%d-%H%M%S}.db"
    save(data / MAIN, target)
    for old in sorted(place.glob("daily-*.db"))[:-KEEP]:
        old.unlink()
    return target


def listed(data: Path) -> list[dict[str, Any]]:
    rows = [
        {"name": f.name, "bytes": f.stat().st_size, "ts": int(f.stat().st_mtime * 1000)} for f in folder_of(data).glob("*.db")
    ]
    return sorted(rows, key=lambda r: (-r["ts"], r["name"]))


def lay_ready(data: Path, name: str) -> dict[str, Any]:
    """Chooses one of the app's own copies to come back at the next start."""
    found = next((f for f in folder_of(data).glob("*.db") if f.name == name), None)
    if found is None:
        raise BackupError("There is no such copy.")
    return lay_ready_bytes(data, found.read_bytes(), "")


def lay_ready_bytes(data: Path, body: bytes, password: str) -> dict[str, Any]:
    """Takes a file the owner kept somewhere else, locked or not."""
    part = data / (READY + ".part")
    part.write_bytes(unlock(body, password) if body.startswith(MAGIC) else body)
    try:
        found = look(part)
    except BackupError:
        part.unlink()
        raise
    os.replace(part, data / READY)
    return found


def put_back(data: Path) -> str:
    """Runs before the records are opened. The records of now are kept as a copy of their own. Returns a line to show."""
    ready, main = data / READY, data / MAIN
    if not ready.exists():
        return ""
    try:
        look(ready)
    except BackupError:
        os.replace(ready, folder_of(data) / "not-restored-damaged.bad")
        return "The chosen backup was damaged, so nothing was changed."
    if main.exists():
        kept = folder_of(data) / f"before-restore-{datetime.now(UTC):%Y-%m-%d-%H%M%S}.db"
        try:
            save(main, kept)
        except (BackupError, sqlite3.Error):
            # The records of now are damaged. They are still set aside as they are, for someone who can repair them.
            os.replace(main, kept.with_suffix(".damaged"))
    for extra in ("-wal", "-shm"):
        (data / (MAIN + extra)).unlink(missing_ok=True)
    os.replace(ready, main)
    return "Your backup was put back. The records from before it are kept in the backups folder."


def _key(password: str, salt: bytes) -> bytes:
    return Scrypt(salt=salt, length=32, n=2**15, r=8, p=1).derive(password.encode())


def lock(body: bytes, password: str) -> bytes:
    """AES-256-GCM. Without the password nobody can read the copy, and that includes its owner."""
    if len(password) < 8:
        raise BackupError("Use a password of at least 8 characters.")
    salt, nonce = os.urandom(SALT), os.urandom(NONCE)
    return MAGIC + salt + nonce + AESGCM(_key(password, salt)).encrypt(nonce, body, MAGIC)


def unlock(body: bytes, password: str) -> bytes:
    rest = body[len(MAGIC) :]
    salt, nonce, locked = rest[:SALT], rest[SALT : SALT + NONCE], rest[SALT + NONCE :]
    try:
        return AESGCM(_key(password, salt)).decrypt(nonce, locked, MAGIC)
    except (InvalidTag, ValueError):
        raise BackupError("The password is wrong, or the file is damaged.") from None


def note(data: Path) -> dict[str, Any]:
    """What the Health screen shows."""
    rows = listed(data)
    return {"copies": rows[:30], "waiting": (data / READY).exists(), "newest_ts": rows[0]["ts"] if rows else None}
