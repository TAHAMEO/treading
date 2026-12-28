"""Position size. Always rounded down, never up, so the planned loss never exceeds the limit."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import ROUND_DOWN, Decimal

from marketmind.core.instruments import Instrument

ZERO = Decimal(0)


@dataclass(frozen=True, slots=True)
class SizeResult:
    volume: Decimal
    reason: str | None
    risk_budget: Decimal
    loss_at_stop: Decimal
    cost_at_stop: Decimal
    notional: Decimal

    @property
    def ok(self) -> bool:
        return self.reason is None and self.volume > 0


def _refuse(reason: str, budget: Decimal = ZERO) -> SizeResult:
    return SizeResult(ZERO, reason, budget, ZERO, ZERO, ZERO)


def cost_per_unit(entry: Decimal, stop: Decimal, inst: Instrument) -> Decimal:
    """Exit slippage plus fees on both sides, for one ounce or coin. Entry already includes spread and slippage."""
    c = inst.costs
    return c.slippage + (entry + stop + c.slippage) * c.fee_bps / 10_000


def size_position(
    equity: Decimal, risk_pct: Decimal, max_leverage: Decimal, entry: Decimal, stop: Decimal, inst: Instrument
) -> SizeResult:
    numbers = (equity, risk_pct, max_leverage, entry, stop)
    if not all(n.is_finite() for n in numbers) or entry <= 0 or stop <= 0 or risk_pct <= 0 or max_leverage <= 0:
        return _refuse("INVALID_INPUT")
    if equity <= 0:
        return _refuse("NO_EQUITY")
    if entry == stop:
        return _refuse("STOP_EQUALS_ENTRY")
    budget = equity * risk_pct / 100
    cost = cost_per_unit(entry, stop, inst)
    loss_per_volume = (abs(entry - stop) + cost) * inst.contract_size
    by_risk = budget / loss_per_volume
    by_leverage = equity * max_leverage / (entry * inst.contract_size)
    raw = min(by_risk, by_leverage, inst.max_volume)
    volume = (raw / inst.volume_step).to_integral_value(ROUND_DOWN) * inst.volume_step
    if volume < inst.min_volume:
        return _refuse("MIN_LOT_EXCEEDS_RISK" if by_risk <= by_leverage else "MIN_LOT_EXCEEDS_LEVERAGE", budget)
    units = volume * inst.contract_size
    return SizeResult(volume, None, budget, volume * loss_per_volume, cost * units, entry * units)
