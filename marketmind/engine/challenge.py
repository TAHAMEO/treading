"""The 20-dollar challenge: a small paper account of its own, and how often such a jump really happened on past days.

It follows the same signals, the same safety checks and the same limits as the main paper account. Real money is never used.
"""

from __future__ import annotations

import json
import sqlite3
from decimal import Decimal
from functools import cache
from pathlib import Path
from typing import Any

from marketmind.core.instruments import INSTRUMENTS
from marketmind.ledger.ledger import Kind, LedgerBook, LedgerName

FILE = Path(__file__).resolve().parent.parent / "research/challenge.json"
START, GOAL = Decimal(20), Decimal(100)


class ChallengeError(ValueError):
    """The message is safe to show."""


@cache
def measured() -> dict[str, Any]:
    found: dict[str, Any] = json.loads(FILE.read_text(encoding="utf-8"))
    return found


def current(db: sqlite3.Connection) -> dict[str, Any] | None:
    row = db.execute("SELECT * FROM challenges WHERE ended_ts IS NULL ORDER BY id DESC LIMIT 1").fetchone()
    return None if row is None else dict(row)


def past(db: sqlite3.Connection) -> list[dict[str, Any]]:
    return [dict(r) for r in db.execute("SELECT * FROM challenges WHERE ended_ts IS NOT NULL ORDER BY id DESC LIMIT 20")]


def begin(db: sqlite3.Connection, book: LedgerBook, start: Decimal, goal: Decimal, now: int) -> None:
    if current(db):
        raise ChallengeError("A challenge is already running. End it first.")
    if goal <= start:
        raise ChallengeError("The goal must be more than the start.")
    left = book.balance(LedgerName.CHALLENGE)
    if left > 0:
        book.post(LedgerName.CHALLENGE, Kind.WITHDRAWAL, -left, now, "Rest of the last challenge")
    # A paper account can end a little below zero after a price jump. The new start covers that.
    book.post(LedgerName.CHALLENGE, Kind.DEPOSIT, start - min(left, Decimal(0)), now, "Start of a challenge")
    db.execute("INSERT INTO challenges(started_ts, start, goal) VALUES (?,?,?)", (now, str(start), str(goal)))


def end(db: sqlite3.Connection, book: LedgerBook, ending: str, now: int) -> None:
    found = current(db)
    if found is None:
        raise ChallengeError("No challenge is running.")
    db.execute(
        "UPDATE challenges SET ended_ts=?, final=?, ending=? WHERE id=?",
        (now, str(book.balance(LedgerName.CHALLENGE)), ending, found["id"]),
    )


def settle(db: sqlite3.Connection, book: LedgerBook, open_trades: int, now: int) -> str:
    """Ends a challenge that reached its goal or has nothing left to trade with. Returns the line to show, or nothing."""
    found = current(db)
    if found is None or open_trades:
        return ""
    balance = book.balance(LedgerName.CHALLENGE)
    if balance >= Decimal(found["goal"]):
        end(db, book, "REACHED", now)
        return f"Challenge reached: {found['start']} became {balance:.2f} USD."
    if balance < Decimal(found["start"]) / 10:
        end(db, book, "EMPTY", now)
        return f"The challenge is over: {balance:.2f} USD is left of {found['start']}."
    return ""


def smallest(symbol: str, price: float, stop_share: float) -> float:
    """What the smallest possible trade risks, in dollars, with a stop this share of the price away, before costs."""
    i = INSTRUMENTS[symbol]
    return float(i.min_volume * i.contract_size) * price * stop_share
