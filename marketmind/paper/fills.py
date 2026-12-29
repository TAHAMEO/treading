"""The one fill simulator. Paper trades (Decimal) and backtests (float) both use it.

When a bar touches both the stop and the target, the stop counts: the order inside a bar is unknown.
"""

from __future__ import annotations

from decimal import Decimal

EIGHT_HOURS = 28_800_000


def entry_price[T: (float, Decimal)](is_long: bool, price: T, half_spread: T, slippage: T) -> T:
    return price + half_spread + slippage if is_long else price - half_spread - slippage


def exit_price[T: (float, Decimal)](is_long: bool, price: T, half_spread: T, slippage: T) -> T:
    return price - half_spread - slippage if is_long else price + half_spread + slippage


def exit_on_range[T: (float, Decimal)](
    is_long: bool, stop: T, target: T | None, first: T, high: T, low: T, half_spread: T, slippage: T
) -> tuple[T, str] | None:
    """Exit for a price path that opened at `first` and stayed between low and high."""
    if is_long:
        if low - half_spread <= stop:
            return min(stop, first - half_spread) - slippage, "STOP"
        if target is not None and reached(is_long, target, high, low, half_spread):
            return target, "TARGET"
        return None
    if high + half_spread >= stop:
        return max(stop, first + half_spread) + slippage, "STOP"
    if target is not None and reached(is_long, target, high, low, half_spread):
        return target, "TARGET"
    return None


def reached[T: (float, Decimal)](is_long: bool, price: T, high: T, low: T, half_spread: T) -> bool:
    """Whether a resting order at a better price would have been filled."""
    return high - half_spread >= price if is_long else low + half_spread <= price


def moved_stop[T: (float, Decimal)](is_long: bool, stop: T, best: T, gap: T) -> T:
    """A moving stop after a candle closes: it follows the best close at a distance and never moves back."""
    return max(stop, best - gap) if is_long else min(stop, best + gap)


def gross_pnl[T: (float, Decimal)](is_long: bool, entry: T, exit_: T, units: T) -> T:
    return (exit_ - entry) * units if is_long else (entry - exit_) * units


def fee[T: (float, Decimal)](price: T, units: T, fee_bps: T) -> T:
    return price * units * fee_bps / 10_000


def holding_cost[T: (float, Decimal)](price: T, units: T, bps_per_8h: T, periods: T) -> T:
    """Funding or swap, always charged as a cost. Real funding can also be a credit, so this is cautious."""
    return price * units * bps_per_8h * periods / 10_000
