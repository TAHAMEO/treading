"""Paper trades: open through the gate, watch stops and targets, close, and book the result."""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Sequence
from dataclasses import dataclass, replace
from decimal import ROUND_DOWN, ROUND_UP, Decimal
from typing import Any

from marketmind.core.instruments import Instrument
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
    half: Decimal | None = None
    """The price at which half is sold early. It stays set afterwards; `half_ts` says when it happened."""
    half_ts: int = 0
    banked_gross: Decimal = ZERO
    banked_costs: Decimal = ZERO
    open_risk: Decimal = ZERO
    score: float | None = None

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
        r["trail"], Decimal(r["best"] or 0), r["moved_ts"], Decimal(r["half"]) if r["half"] else None, r["half_ts"],
        Decimal(r["banked_gross"]), Decimal(r["banked_costs"]), Decimal(r["open_risk"] or r["risk"]), r["score"],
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

    def adds_up(self, ledger: LedgerName) -> bool:
        """Every account line of a trade, added up again and held against the trade itself."""
        booked: dict[int, Decimal] = {}
        for x in self.book.entries(ledger):
            if "trade" in x.meta:
                booked[x.meta["trade"]] = booked.get(x.meta["trade"], ZERO) + x.amount
        rows = self.db.execute("SELECT * FROM trades WHERE ledger = ?", (ledger.value,)).fetchall()
        for r in rows:
            closed = r["status"] == "CLOSED"
            gross, costs = (r["gross"], r["costs"]) if closed else (r["banked_gross"], r["banked_costs"])
            if booked.pop(r["id"], ZERO) != Decimal(gross) - Decimal(costs):
                return False
        return not booked

    def open(
        self, setup: Setup, gate: GateResult, inst: Instrument, now: int, hold_ms: int, evidence: Any,
        ledger: LedgerName | None = None,
    ) -> int:  # fmt: skip
        size, entry = gate.size, gate.entry
        if gate.primary is not None or size is None or entry is None or not size.ok:
            raise ValueError("The safety gate did not allow this trade.")
        ledger = ledger or ledger_for(inst)
        if (ledger is LedgerName.PRACTICE) != inst.simulated:
            raise ValueError("Made-up prices and real prices never share an account.")
        stop = to_decimal(setup.stop)
        early = entry + to_decimal(setup.half) * (entry - stop)
        half = str(early.quantize(Decimal(1).scaleb(-inst.decimals - 1))) if setup.half else ""
        cur = self.db.execute(
            "INSERT INTO trades(ledger, symbol, strategy, timeframe, side, volume, units, entry, stop, target, risk, "
            "opened_ts, checked_ts, expires_ts, status, reason, evidence, trail, best, moved_ts, half, open_risk, score) "
            "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,'OPEN',?,?,?,?,?,?,?,?)",
            (
                ledger.value, inst.symbol, setup.strategy, setup.timeframe, setup.side.value,
                str(size.volume), str(size.volume * inst.contract_size), str(entry), str(stop),
                "" if setup.target is None else str(to_decimal(setup.target)), str(size.loss_at_stop), now, now,
                NO_LIMIT if setup.trail else now + hold_ms, setup.reason, json.dumps(evidence), setup.trail,
                str(to_decimal(setup.entry)), setup.created_ts,
                half, str(size.loss_at_stop), setup.score,
            ),
        )  # fmt: skip
        return int(cur.lastrowid or 0)

    def move_stop(self, t: PaperTrade) -> None:
        self.db.execute(
            "UPDATE trades SET stop=?, best=?, moved_ts=? WHERE id=? AND status='OPEN'",
            (str(t.stop), str(t.best), t.moved_ts, t.id),
        )

    def take_half(self, t: PaperTrade, price: Decimal, now: int, inst: Instrument) -> PaperTrade:
        """Sells half early and moves the stop to the entry. The smallest size cannot be split: there only the stop moves."""
        step = inst.volume_step * inst.contract_size
        units = (t.units / 2 / step).to_integral_value(ROUND_DOWN) * step
        part = replace(t, units=units)
        gross = fills.gross_pnl(t.is_long, t.entry, price, units).quantize(CENT)
        costs = costs_so_far(part, price, now, inst).quantize(CENT, ROUND_UP)
        done = replace(
            t, units=t.units - units, stop=fills.moved_stop(t.is_long, t.stop, t.entry, ZERO), half_ts=now, checked_ts=now,
            banked_gross=gross, banked_costs=costs, open_risk=ZERO,
        )  # fmt: skip
        saved = self.db.execute(
            "UPDATE trades SET units=?, stop=?, half_ts=?, checked_ts=?, banked_gross=?, banked_costs=?, open_risk='0' "
            "WHERE id=? AND status='OPEN' AND half_ts=0",
            (str(done.units), str(done.stop), now, now, str(gross), str(costs), t.id),
        )
        if saved.rowcount != 1:
            raise ValueError("Half of that trade was already sold.")
        if units:
            self._book(t, gross, costs, now, "half")
        return done

    def _book(self, t: PaperTrade, gross: Decimal, costs: Decimal, now: int, word: str) -> None:
        meta = {"trade": t.id}
        self.book.post(t.ledger, Kind.TRADE_PNL, gross, now, f"Trade {t.id} {word}", meta)
        if costs > 0:
            self.book.post(t.ledger, Kind.FEE, -costs, now, f"Trade {t.id} costs", meta)

    def close(self, t: PaperTrade, price: Decimal, reason: str, now: int, inst: Instrument) -> Decimal:
        gross = fills.gross_pnl(t.is_long, t.entry, price, t.units).quantize(CENT)
        costs = costs_so_far(t, price, now, inst).quantize(CENT, ROUND_UP)
        done = self.db.execute(
            "UPDATE trades SET status='CLOSED', exit=?, closed_ts=?, exit_reason=?, gross=?, costs=?, checked_ts=? "
            "WHERE id=? AND status='OPEN'",
            (str(price), now, reason, str(gross + t.banked_gross), str(costs + t.banked_costs), now, t.id),
        )
        if done.rowcount != 1:
            raise ValueError("That trade is already closed.")
        self._book(t, gross, costs, now, reason.lower())
        return gross + t.banked_gross - costs - t.banked_costs


def follow(t: PaperTrade, bar: Bar, step_ms: int, atr: float, decimals: int) -> PaperTrade:
    """The trade after one more candle of its own timeframe has closed: same rule as in the backtest."""
    close = to_decimal(bar.close)
    best = max(t.best, close) if t.is_long else min(t.best, close)
    gap = to_decimal(t.trail * atr)
    stop = fills.moved_stop(t.is_long, t.stop, best, gap).quantize(Decimal(1).scaleb(-decimals - 1))
    return replace(t, best=best, stop=stop, moved_ts=bar.ts + step_ms)


def check_quote(t: PaperTrade, quote: Quote, inst: Instrument) -> tuple[Decimal, str] | None:
    """Stops and targets against the live price you could actually trade at. HALF means only half is sold."""
    p = quote.bid if t.is_long else quote.ask
    hit = fills.exit_on_range(t.is_long, t.stop, t.target, p, p, p, ZERO, inst.costs.slippage)
    if hit is None and t.half is not None and not t.half_ts and fills.reached(t.is_long, t.half, p, p, ZERO):
        return t.half, "HALF"
    return hit


def check_bars(t: PaperTrade, bars: Sequence[Bar], step_ms: int, inst: Instrument) -> tuple[Decimal, str, int] | None:
    """Replay the time the app was closed, candle by candle, so no stop is missed. Stops at the first thing that happened."""
    half = inst.costs.assumed_spread / 2
    for b in bars:
        if not b.closed or b.ts + step_ms <= t.checked_ts:
            continue
        target, half_price = t.target, None if t.half_ts else t.half
        if b.ts < t.opened_ts:
            # The trade opened inside this candle. Its high and low may be older than the trade, so only a stop
            # counts, and only when the candle is short: the careful answer to a question it cannot settle.
            if step_ms > EXACT_OPENING_MS:
                continue
            target = half_price = None
        first, high, low = (to_decimal(x) for x in (b.open, b.high, b.low))
        if b.ts < t.opened_ts:
            first = t.entry
        hit = fills.exit_on_range(t.is_long, t.stop, target, first, high, low, half, inst.costs.slippage)
        if hit:
            return *hit, b.ts + step_ms
        if half_price is not None and fills.reached(t.is_long, half_price, high, low, half):
            return half_price, "HALF", b.ts + step_ms
        if b.ts + step_ms >= t.expires_ts:
            return (
                fills.exit_price(t.is_long, to_decimal(b.close), half, inst.costs.slippage),
                "TIME",
                b.ts + step_ms,
            )
    return None
