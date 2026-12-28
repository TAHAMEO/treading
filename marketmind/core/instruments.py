"""What each instrument is, what it costs, and which data it really has."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal

D = Decimal
FLOW = frozenset({"bars", "quote", "book", "trades", "open_interest", "funding", "liquidations"})
PRICE_ONLY = frozenset({"bars", "quote"})


@dataclass(frozen=True, slots=True)
class CostModel:
    """Costs used by both paper trades and backtests. fee_bps is per side; 1 bp is 0.01%."""

    name: str
    fee_bps: Decimal
    slippage: Decimal
    assumed_spread: Decimal
    holding_bps_per_8h: Decimal


@dataclass(frozen=True, slots=True)
class Instrument:
    symbol: str
    name: str
    source: str
    venue_symbol: str
    kind: str
    unit: str
    contract_size: Decimal
    volume_step: Decimal
    min_volume: Decimal
    max_volume: Decimal
    volume_name: str
    tick: Decimal
    decimals: int
    capabilities: frozenset[str]
    costs: CostModel
    is_gold: bool
    simulated: bool
    is_crypto: bool
    note: str


OKX_COSTS = "OKX regular taker fee"
INSTRUMENTS: dict[str, Instrument] = {
    i.symbol: i
    for i in (
        Instrument(
            "DEMO-GOLD",
            "Practice gold (simulated)",
            "demo",
            "DEMO",
            "simulated",
            "oz",
            D("100"),
            D("0.01"),
            D("0.01"),
            D("50"),
            "lots",
            D("0.1"),
            1,
            FLOW,
            CostModel("Practice costs", D("0.3"), D("0.1"), D("0.3"), D("0.1")),
            is_gold=True,
            simulated=True,
            is_crypto=False,
            note="Made-up prices for learning the app. They say nothing about the real market.",
        ),
        Instrument(
            "XAU-PERP",
            "Gold perpetual (OKX)",
            "okx",
            "XAU-USDT-SWAP",
            "perpetual",
            "oz",
            D("0.001"),
            D("1"),
            D("1"),
            D("10000000"),
            "contracts",
            D("0.1"),
            1,
            FLOW,
            CostModel(OKX_COSTS, D("5"), D("0.1"), D("0.1"), D("1")),
            is_gold=True,
            simulated=False,
            is_crypto=False,
            note="A crypto-exchange contract that follows the gold price. It is not your broker's XAUUSD "
            "and not COMEX futures. At weekends it trades without the main gold market.",
        ),
        Instrument(
            "XAUUSD",
            "Gold CFD (your MT5 broker)",
            "mt5",
            "XAUUSD",
            "cfd",
            "oz",
            D("100"),
            D("0.01"),
            D("0.01"),
            D("50"),
            "lots",
            D("0.01"),
            2,
            PRICE_ONLY,
            CostModel("Broker CFD estimate", D("0"), D("0.05"), D("0.35"), D("0.5")),
            is_gold=True,
            simulated=False,
            is_crypto=False,
            note="Your broker's own price feed. It has no exchange trades and no real order book.",
        ),
        Instrument(
            "BTC-PERP",
            "Bitcoin perpetual (OKX)",
            "okx",
            "BTC-USDT-SWAP",
            "perpetual",
            "BTC",
            D("0.01"),
            D("0.01"),
            D("0.01"),
            D("100000"),
            "contracts",
            D("0.1"),
            1,
            FLOW,
            CostModel(OKX_COSTS, D("5"), D("0.1"), D("0.1"), D("1")),
            is_gold=False,
            simulated=False,
            is_crypto=True,
            note="A crypto-exchange contract that follows Bitcoin.",
        ),
        Instrument(
            "ETH-PERP",
            "Ether perpetual (OKX)",
            "okx",
            "ETH-USDT-SWAP",
            "perpetual",
            "ETH",
            D("0.1"),
            D("0.01"),
            D("0.01"),
            D("100000"),
            "contracts",
            D("0.01"),
            2,
            FLOW,
            CostModel(OKX_COSTS, D("5"), D("0.01"), D("0.01"), D("1")),
            is_gold=False,
            simulated=False,
            is_crypto=True,
            note="A crypto-exchange contract that follows Ether.",
        ),
    )
}


def get_instrument(symbol: str) -> Instrument:
    try:
        return INSTRUMENTS[symbol]
    except KeyError:
        raise ValueError(f"Unknown instrument: {symbol}") from None
