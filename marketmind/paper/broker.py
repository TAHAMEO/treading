"""Paper trades: open through the gate, watch stops and targets, close, and book the result."""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Sequence
from dataclasses import dataclass, replace
from decimal import ROUND_UP, Decimal
from typing import Any

from marketmind.core.instruments import Instrument, get_instrument
from marketmind.core.types import Bar, Quote, Setup, Side, to_decimal
from marketmind.ledger.ledger import Kind, LedgerBook, LedgerName
from marketmind.paper import fills
from marketmind.risk.gate import GateResult

CENT = Decimal("0.01")
ZERO = Decimal(0)
MAX_HOLD_BARS = 96
NO_LIMIT = 4_102_444_800_000
"""The year 2100: a trade with a moving stop has no time limit."""
EXACT_OPENING_MS = 300_000


@dataclass(frozen=True, slots=True)
class PaperTrade:
    id: int
    ledger: LedgerName
    symbol: str
    strategy: str
    timeframe: str
    side: Side
    volume: Decimal
    units: Decimal
    entry: Decimal
    stop: Decimal
    target: Decimal | None
    risk: Decimal
    opened_ts: int
    checked_ts: int
    expires_ts: int
    trail: float = 0.0
    best: Decimal = ZERO
    moved_ts: int = 0

    @property
    def is_long(self) -> bool:
        return self.side is Side.LONG


def ledger_for(inst: Instrument) -> LedgerName:
    """Made-up prices never mix with paper results from the real market."""
    return LedgerName.PRACTICE if inst.simulated else LedgerName.PAPER


def _trade(r: sqlite3.Row) -> PaperTrade:
    return PaperTrade(
        r["id"], LedgerName(r["ledger"]), r["symbol"], r["strategy"], r["timeframe"], Side(r["side"]),
        Decimal(r["volume"]), Decimal(r["units"]), Decimal(r["entry"]), Decimal(r["stop"]),
        Decimal(r["target"]) if r["target"] else None, Decimal(r["risk"]), r["opened_ts"], r["checked_ts"], r["expires_ts"],
        r["trail"], Decimal(r["best"] or 0), r["moved_ts"],
    )  # fmt: skip


def costs_so_far(t: PaperTrade, exit_price: Decimal, now: int, inst: Instrument) -> Decimal:
    c = inst.costs
    periods = Decimal(max(0, now - t.opened_ts)) / fills.EIGHT_HOURS
    return (
        fills.fee(t.entry, t.units, c.fee_bps)
        + fills.fee(exit_price, t.units, c.fee_bps)
        + fills.holding_cost(t.entry, t.units, c.holding_bps_per_8h, periods)
    )


def floating(t: PaperTrade, quote: Quote, now: int, inst: Instrument) -> Decimal:
    price = fills.exit_price(t.is_long, quote.bid if t.is_long else quote.ask, ZERO, inst.costs.slippage)
    return fills.gross_pnl(t.is_long, t.entry, price, t.units) - costs_so_far(t, price, now, inst)


class PaperBroker:
    """Works inside the caller's database transaction."""

    def __init__(self, db: sqlite3.Connection, book: LedgerBook) -> None:
        self.db = db
        self.book = book

    def open_trades(self, ledger: LedgerName | None = None) -> list[PaperTrade]:
        rows = self.db.execute("SELECT * FROM trades WHERE status = 'OPEN' ORDER BY id").fetchall()
        return [t for t in map(_trade, rows) if ledger is None or t.ledger is ledger]

    def open(self, setup: Setup, gate: GateResult, inst: Instrument, now: int, hold_ms: int, evidence: Any) -> int:
        size, entry = gate.size, gate.entry
        if gate.primary is not None or size is None or entry is None or not size.ok:
            raise ValueError("The safety gate did not allow this trade.")
        cur = self.db.execute(
            "INSERT INTO trades(ledger, symbol, strategy, timeframe, side, volume, units, entry, stop, target, risk, "
            "opened_ts, checked_ts, expires_ts, status, reason, evidence, trail, best, moved_ts) "
            "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,'OPEN',?,?,?,?,?)",
            (
                ledger_for(inst).value, inst.symbol, setup.strategy, setup.timeframe, setup.side.value, str(size.volume),
                str(size.volume * inst.contract_size), str(entry), str(to_decimal(setup.stop)),
                "" if setup.target is None else str(to_decimal(setup.target)), str(size.loss_at_stop), now, now,
                NO_LIMIT if setup.trail else now + hold_ms, setup.reason, json.dumps(evidence), setup.trail,
                str(to_decimal(setup.entry)), setup.created_ts,
            ),
        )  # fmt: skip
        return int(cur.lastrowid or 0)

    def move_stop(self, t: PaperTrade) -> None:
        self.db.execute(
            "UPDATE trades SET stop=?, best=?, moved_ts=? WHERE id=? AND status='OPEN'",
            (str(t.stop), str(t.best), t.moved_ts, t.id),
        )

    def close(self, t: PaperTrade, price: Decimal, reason: str, now: int, inst: Instrument) -> Decimal:
        gross = fills.gross_pnl(t.is_long, t.entry, price, t.units).quantize(CENT)
        costs = costs_so_far(t, price, now, inst).quantize(CENT, ROUND_UP)
        done = self.db.execute(
            "UPDATE trades SET status='CLOSED', exit=?, closed_ts=?, exit_reason=?, gross=?, costs=?, checked_ts=? "
            "WHERE id=? AND status='OPEN'",
            (str(price), now, reason, str(gross), str(costs), now, t.id),
        )
        if done.rowcount != 1:
            raise ValueError("That trade is already closed.")
        meta = {"trade": t.id}
        self.book.post(t.ledger, Kind.TRADE_PNL, gross, now, f"Trade {t.id} {reason.lower()}", meta)
        if costs > 0:
            self.book.post(t.ledger, Kind.FEE, -costs, now, f"Trade {t.id} costs", meta)
        return gross - costs


def follow(t: PaperTrade, bar: Bar, step_ms: int, atr: float, decimals: int) -> PaperTrade:
    """The trade after one more candle of its own timeframe has closed: same rule as in the backtest."""
    close = to_decimal(bar.close)
    best = max(t.best, close) if t.is_long else min(t.best, close)
    gap = to_decimal(t.trail * atr)
    stop = fills.moved_stop(t.is_long, t.stop, best, gap).quantize(Decimal(1).scaleb(-decimals - 1))
    return replace(t, best=best, stop=stop, moved_ts=bar.ts + step_ms)


def check_quote(t: PaperTrade, quote: Quote, inst: Instrument) -> tuple[Decimal, str] | None:
    """Stops and targets against the live price you could actually trade at."""
    p = quote.bid if t.is_long else quote.ask
    return fills.exit_on_range(t.is_long, t.stop, t.target, p, p, p, ZERO, inst.costs.slippage)


def check_bars(t: PaperTrade, bars: Sequence[Bar], step_ms: int, inst: Instrument) -> tuple[Decimal, str, int] | None:
    """Replay the time the app was closed, candle by candle, so no stop is missed."""
    half = inst.costs.assumed_spread / 2
    for b in bars:
        if not b.closed or b.ts + step_ms <= t.checked_ts:
            continue
        target = t.target
        if b.ts < t.opened_ts:
            # The trade opened inside this candle. Its high and low may be older than the trade, so only a stop
            # counts, and only when the candle is short: the careful answer to a question it cannot settle.
            if step_ms > EXACT_OPENING_MS:
                continue
            target = None
        first, high, low = (to_decimal(x) for x in (b.open, b.high, b.low))
        if b.ts < t.opened_ts:
            first = t.entry
        hit = fills.exit_on_range(t.is_long, t.stop, target, first, high, low, half, inst.costs.slippage)
        if hit:
            return *hit, b.ts + step_ms
        if b.ts + step_ms >= t.expires_ts:
            return (
                fills.exit_price(t.is_long, to_decimal(b.close), half, inst.costs.slippage),
                "TIME",
                b.ts + step_ms,
            )
    return None


def instrument_of(t: PaperTrade) -> Instrument:
    return get_instrument(t.symbol)
