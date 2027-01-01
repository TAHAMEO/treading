"""Separate, append-only, hash-chained ledgers. Mistakes are reversed, not edited. Nothing moves between ledgers."""

from __future__ import annotations

import hashlib
import json
import sqlite3
from dataclasses import dataclass
from decimal import Decimal
from enum import StrEnum
from typing import Any

ZERO = Decimal(0)
MAX_AMOUNT = Decimal("1e15")


class LedgerName(StrEnum):
    PRACTICE = "PRACTICE"
    PAPER = "PAPER"
    CHALLENGE = "CHALLENGE"
    """A small paper account of its own: how far does a little money get at the normal limits?"""
    REAL_RECORD = "REAL_RECORD"
    INVESTING = "INVESTING"


class Kind(StrEnum):
    DEPOSIT = "DEPOSIT"
    WITHDRAWAL = "WITHDRAWAL"
    TRADE_PNL = "TRADE_PNL"
    FEE = "FEE"
    BUY = "BUY"
    SELL = "SELL"
    REVERSAL = "REVERSAL"


SIMULATED = (LedgerName.PRACTICE, LedgerName.PAPER, LedgerName.CHALLENGE)
ALLOWED: dict[LedgerName, frozenset[Kind]] = {
    LedgerName.PRACTICE: frozenset({Kind.DEPOSIT, Kind.WITHDRAWAL, Kind.TRADE_PNL, Kind.FEE}),
    LedgerName.PAPER: frozenset({Kind.DEPOSIT, Kind.WITHDRAWAL, Kind.TRADE_PNL, Kind.FEE}),
    LedgerName.CHALLENGE: frozenset({Kind.DEPOSIT, Kind.WITHDRAWAL, Kind.TRADE_PNL, Kind.FEE}),
    LedgerName.REAL_RECORD: frozenset({Kind.DEPOSIT, Kind.WITHDRAWAL, Kind.TRADE_PNL, Kind.FEE}),
    LedgerName.INVESTING: frozenset({Kind.BUY, Kind.SELL}),
}


class LedgerError(ValueError):
    """The entry was refused. The message is safe to show the owner."""


@dataclass(frozen=True, slots=True)
class Tx:
    id: int
    ledger: LedgerName
    seq: int
    kind: Kind
    amount: Decimal
    ts: int
    note: str
    meta: dict[str, Any]
    reverses: int | None
    prev_hash: str
    hash: str


@dataclass(frozen=True, slots=True)
class Holding:
    asset: str
    quantity: Decimal
    cost: Decimal

    @property
    def average_price(self) -> Decimal:
        return self.cost / self.quantity if self.quantity else ZERO


SCHEMA = """
CREATE TABLE IF NOT EXISTS ledger(
  id INTEGER PRIMARY KEY AUTOINCREMENT, ledger TEXT NOT NULL, seq INTEGER NOT NULL, kind TEXT NOT NULL,
  amount TEXT NOT NULL, ts INTEGER NOT NULL, note TEXT NOT NULL, meta TEXT NOT NULL, reverses INTEGER UNIQUE,
  prev_hash TEXT NOT NULL, hash TEXT NOT NULL, UNIQUE(ledger, seq));
CREATE TRIGGER IF NOT EXISTS ledger_no_update BEFORE UPDATE ON ledger
  BEGIN SELECT RAISE(ABORT, 'ledger is append-only'); END;
CREATE TRIGGER IF NOT EXISTS ledger_no_delete BEFORE DELETE ON ledger
  BEGIN SELECT RAISE(ABORT, 'ledger is append-only'); END;
"""


def _digest(
    ledger: str,
    seq: int,
    kind: str,
    amount: str,
    ts: int,
    note: str,
    meta: str,
    reverses: int | None,
    prev: str,
) -> str:
    body = json.dumps([ledger, seq, kind, amount, ts, note, meta, reverses, prev], ensure_ascii=False)
    return hashlib.sha256(body.encode()).hexdigest()


class LedgerBook:
    """Reads and appends. The caller owns the database transaction."""

    def __init__(self, db: sqlite3.Connection) -> None:
        self.db = db

    def entries(self, ledger: LedgerName) -> list[Tx]:
        rows = self.db.execute(
            "SELECT id, ledger, seq, kind, amount, ts, note, meta, reverses, prev_hash, hash "
            "FROM ledger WHERE ledger = ? ORDER BY seq",
            (ledger.value,),
        )
        return [
            Tx(
                r[0],
                LedgerName(r[1]),
                r[2],
                Kind(r[3]),
                Decimal(r[4]),
                r[5],
                r[6],
                json.loads(r[7]),
                r[8],
                r[9],
                r[10],
            )
            for r in rows
        ]

    def balance(self, ledger: LedgerName, before_ts: int | None = None) -> Decimal:
        return sum((t.amount for t in self.entries(ledger) if before_ts is None or t.ts < before_ts), ZERO)

    def _trading_since(self, ledger: LedgerName, ts: int) -> list[Decimal]:
        """Profits, losses and fees since a moment. Deposits are not results, so they cannot hide a loss."""
        entries = {t.id: t for t in self.entries(ledger)}

        def root(t: Tx) -> Kind:
            while t.reverses is not None:
                t = entries[t.reverses]
            return t.kind

        return [t.amount for t in entries.values() if t.ts >= ts and root(t) in (Kind.TRADE_PNL, Kind.FEE)]

    def trading_result_since(self, ledger: LedgerName, ts: int) -> Decimal:
        return sum(self._trading_since(ledger, ts), ZERO)

    def fall_since(self, ledger: LedgerName, ts: int) -> Decimal:
        """How far the trading result now stands below its best point since a moment."""
        total = best = ZERO
        for amount in self._trading_since(ledger, ts):
            total += amount
            best = max(best, total)
        return best - total

    def _insert(
        self,
        ledger: LedgerName,
        kind: Kind,
        amount: Decimal,
        ts: int,
        note: str,
        meta: dict[str, Any],
        reverses: int | None,
    ) -> Tx:
        last = self.db.execute(
            "SELECT seq, hash FROM ledger WHERE ledger = ? ORDER BY seq DESC LIMIT 1", (ledger.value,)
        ).fetchone()
        seq, prev = (last[0] + 1, last[1]) if last else (1, "0" * 64)
        text, meta_text = str(amount), json.dumps(meta, sort_keys=True, ensure_ascii=False)
        digest = _digest(ledger.value, seq, kind.value, text, ts, note, meta_text, reverses, prev)
        cur = self.db.execute(
            "INSERT INTO ledger(ledger, seq, kind, amount, ts, note, meta, reverses, prev_hash, hash) "
            "VALUES (?,?,?,?,?,?,?,?,?,?)",
            (ledger.value, seq, kind.value, text, ts, note, meta_text, reverses, prev, digest),
        )
        return Tx(int(cur.lastrowid or 0), ledger, seq, kind, amount, ts, note, meta, reverses, prev, digest)

    def post(
        self,
        ledger: LedgerName,
        kind: Kind,
        amount: Decimal,
        ts: int,
        note: str = "",
        meta: dict[str, Any] | None = None,
    ) -> Tx:
        if kind not in ALLOWED[ledger]:
            raise LedgerError(f"{kind.value} entries do not belong in the {ledger.value} ledger.")
        if not amount.is_finite() or abs(amount) > MAX_AMOUNT:
            raise LedgerError("That amount is not a usable number.")
        if kind is Kind.DEPOSIT and amount <= 0:
            raise LedgerError("A deposit must be more than zero.")
        if kind in (Kind.WITHDRAWAL, Kind.FEE) and amount >= 0:
            raise LedgerError("This entry must reduce the balance.")
        if kind is Kind.WITHDRAWAL and ledger in SIMULATED and self.balance(ledger) + amount < 0:
            raise LedgerError("There is not enough money in this account.")
        return self._insert(ledger, kind, amount, ts, note, meta or {}, None)

    def invest(self, kind: Kind, asset: str, quantity: Decimal, price: Decimal, fee: Decimal, ts: int, note: str = "") -> Tx:
        if kind not in (Kind.BUY, Kind.SELL):
            raise LedgerError("Only buys and sells can be recorded here.")
        if not all(n.is_finite() for n in (quantity, price, fee)) or quantity <= 0 or price <= 0 or fee < 0:
            raise LedgerError("Quantity and price must be more than zero, and the fee cannot be negative.")
        cash = -(quantity * price + fee) if kind is Kind.BUY else quantity * price - fee
        meta = {"asset": asset, "quantity": str(quantity), "price": str(price), "fee": str(fee)}
        if kind is Kind.SELL and self._quantity(asset) < quantity:
            raise LedgerError(f"You recorded less {asset} than this.")
        return self.post(LedgerName.INVESTING, kind, cash, ts, note, meta)

    def reverse(self, tx_id: int, ts: int, note: str = "") -> Tx:
        row = self.db.execute("SELECT ledger, amount FROM ledger WHERE id = ?", (tx_id,)).fetchone()
        if row is None:
            raise LedgerError("That entry does not exist.")
        if self.db.execute("SELECT 1 FROM ledger WHERE reverses = ?", (tx_id,)).fetchone():
            raise LedgerError("That entry was already reversed.")
        ledger, amount = LedgerName(row[0]), Decimal(row[1])
        if ledger in SIMULATED and self.balance(ledger) - amount < 0:
            raise LedgerError("Reversing this would make the balance negative.")
        if ledger is LedgerName.INVESTING:
            self._check_history([*self.entries(ledger)], undo=tx_id)
        return self._insert(ledger, Kind.REVERSAL, -amount, ts, note, {"entry": tx_id}, tx_id)

    def transfer(self, source: LedgerName, target: LedgerName, amount: Decimal) -> None:
        """Kept so that every attempt is refused in one place."""
        raise LedgerError(f"Money cannot move from {source.value} to {target.value}. The ledgers are separate.")

    @staticmethod
    def active(entries: list[Tx], undo: int | None = None) -> list[Tx]:
        """Entries in force: not reversed, or reversed and then restored."""
        reversed_by = {t.reverses: t.id for t in entries if t.reverses is not None}
        if undo is not None:
            reversed_by[undo] = -1

        def in_force(tx_id: int) -> bool:
            on = True
            while tx_id in reversed_by:
                tx_id = reversed_by[tx_id]
                on = not on
            return on

        return [t for t in entries if t.kind is not Kind.REVERSAL and in_force(t.id)]

    def _check_history(self, entries: list[Tx], undo: int) -> None:
        held: dict[str, Decimal] = {}
        for t in self.active(entries, undo):
            asset, qty = t.meta["asset"], Decimal(t.meta["quantity"])
            held[asset] = held.get(asset, ZERO) + (qty if t.kind is Kind.BUY else -qty)
            if held[asset] < 0:
                raise LedgerError(f"A later sale of {asset} depends on this entry. Reverse that sale first.")

    def _quantity(self, asset: str) -> Decimal:
        return next((h.quantity for h in self.holdings() if h.asset == asset), ZERO)

    def holdings(self) -> list[Holding]:
        """Average-cost holdings from entries in force."""
        held: dict[str, tuple[Decimal, Decimal]] = {}
        for t in self.active(self.entries(LedgerName.INVESTING)):
            asset, qty = t.meta["asset"], Decimal(t.meta["quantity"])
            have, cost = held.get(asset, (ZERO, ZERO))
            if t.kind is Kind.BUY:
                held[asset] = (have + qty, cost - t.amount)
            else:
                left = have - qty
                held[asset] = (left, cost * left / have if have else ZERO)
        return [Holding(a, q, c) for a, (q, c) in sorted(held.items()) if q > 0]

    def verify(self, ledger: LedgerName) -> bool:
        """Recompute the whole chain. False means a record was changed outside the app."""
        prev = "0" * 64
        rows = self.db.execute(
            "SELECT seq, kind, amount, ts, note, meta, reverses, prev_hash, hash FROM ledger WHERE ledger = ? ORDER BY seq",
            (ledger.value,),
        )
        for seq, r in enumerate(rows, start=1):
            if r[0] != seq or r[7] != prev or r[8] != _digest(ledger.value, r[0], r[1], r[2], r[3], r[4], r[5], r[6], prev):
                return False
            prev = r[8]
        return True
