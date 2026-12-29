"""Everything known about one instrument, and whether each part can be trusted right now."""

from __future__ import annotations

from collections import deque
from collections.abc import Iterable
from dataclasses import dataclass, field, replace
from decimal import Decimal
from itertools import pairwise

from marketmind.book.sync import OrderBook, WallTracker
from marketmind.core.instruments import Instrument
from marketmind.core.types import TIMEFRAMES, Availability, Bar, Liquidation, Quote, Trade
from marketmind.features.orderflow import FlowStore

KEEP_BARS = 1500
A = Availability
LIVE_CHANNELS = ("quote", "book", "trades")
MAX_AGE_MS = {
    "quote": 15_000,
    "book": 15_000,
    "trades": 15_000,
    "open_interest": 90_000,
    "funding": 300_000,
    "liquidations": 90_000,
}
CHANNEL_NAMES = {
    "bars": "Candles",
    "quote": "Live price",
    "book": "Order book",
    "trades": "Trades",
    "open_interest": "Open interest",
    "funding": "Funding rate",
    "liquidations": "Forced closes",
}


@dataclass(slots=True)
class HeatColumn:
    ts: int
    mid: float
    bids: list[tuple[float, float]]
    asks: list[tuple[float, float]]


@dataclass(slots=True)
class MarketState:
    inst: Instrument
    bars: dict[str, list[Bar]] = field(default_factory=dict)
    bars_ok_ts: dict[str, int] = field(default_factory=dict)
    quote: Quote | None = None
    book: OrderBook = field(default_factory=OrderBook)
    walls: WallTracker = field(default_factory=WallTracker)
    flow: FlowStore = field(init=False)
    liquidations: deque[Liquidation] = field(default_factory=lambda: deque(maxlen=500))
    open_interest: deque[tuple[int, float]] = field(default_factory=lambda: deque(maxlen=2000))
    funding_rate: float | None = None
    funding_next_ts: int | None = None
    heat: deque[HeatColumn] = field(default_factory=lambda: deque(maxlen=900))
    ok_ts: dict[str, int] = field(default_factory=dict)
    connected: bool = False
    message: str = "Not started yet."

    def __post_init__(self) -> None:
        self.flow = FlowStore(self.price_bucket(), self.inst.decimals)

    def price_bucket(self) -> float:
        return {"BTC-PERP": 10.0, "ETH-PERP": 1.0}.get(self.inst.symbol, 0.5)

    # --- candles ---------------------------------------------------------------------------------
    def merge_bars(self, timeframe: str, incoming: Iterable[Bar], now: int) -> None:
        """Newer data wins, except that a closed candle is never replaced by a forming one."""
        rows = {b.ts: b for b in self.bars.get(timeframe, [])}
        for b in incoming:
            if not b.is_valid():
                continue
            old = rows.get(b.ts)
            if old is None or b.closed or not old.closed:
                rows[b.ts] = b
        self.bars[timeframe] = [rows[t] for t in sorted(rows)][-KEEP_BARS:]
        self.bars_ok_ts[timeframe] = now

    def trade_into_bars(self, t: Trade) -> None:
        """Keep the forming candle moving between refreshes. Only the source can close a candle."""
        for name, step in TIMEFRAMES.items():
            rows = self.bars.get(name)
            if not rows:
                continue
            last, start = rows[-1], t.ts - t.ts % step
            if start == last.ts and not last.closed:
                rows[-1] = replace(
                    last,
                    high=max(last.high, t.price),
                    low=min(last.low, t.price),
                    close=t.price,
                    volume=last.volume + t.qty,
                )
            elif start > last.ts:
                rows.append(Bar(start, t.price, t.price, t.price, t.price, t.qty, closed=False))
                del rows[:-KEEP_BARS]

    def closed_bars(self, timeframe: str) -> list[Bar]:
        return [b for b in self.bars.get(timeframe, []) if b.closed]

    def bars_status(self, timeframe: str, now: int) -> tuple[Availability, str]:
        rows = self.closed_bars(timeframe)
        step = TIMEFRAMES[timeframe]
        if not rows:
            return (A.COLLECTING, "Loading candles.") if self.connected else (A.NOT_CONNECTED, self.message)
        if self.inst.kind != "cfd":
            recent = rows[-120:]
            if any(b.ts - a.ts != step for a, b in pairwise(recent)):
                return A.INVALID, "Some recent candles are missing."
            if now > rows[-1].ts + 2 * step + 60_000:
                return A.STALE, "The newest candle is late."
        elif now - self.bars_ok_ts.get(timeframe, 0) > max(120_000, step // 4):
            return A.STALE, "Candles have not been refreshed."
        return A.VERIFIED, "Candles are complete and up to date."

    # --- live data -------------------------------------------------------------------------------
    def quote_from_book(self) -> None:
        best = self.book.best()
        if best:
            self.quote = Quote(Decimal(str(best[0])), Decimal(str(best[1])), self.book.ts)
            self.ok_ts["quote"] = self.ok_ts["book"] = self.book.ts

    def add_heat(self, now: int, depth: int = 60) -> None:
        top = self.book.top(depth)
        if top:
            self.heat.append(HeatColumn(now, (top[0][0][0] + top[1][0][0]) / 2, *top))

    def lost_connection(self, message: str) -> None:
        self.connected = False
        self.message = message
        self.book.drop()

    def status(self, channel: str, now: int) -> tuple[Availability, str]:
        """Judged by the age of real data. An open connection proves nothing, but a lost one counts at once."""
        name = CHANNEL_NAMES[channel]
        if channel not in self.inst.capabilities:
            return A.NOT_SUPPORTED, f"{name} does not exist for {self.inst.name}."
        if channel == "bars":
            return self.bars_status("15m", now)
        if channel == "book" and self.connected and not self.book.usable and self.book.seq >= 0:
            return A.INVALID, "The order book is out of sync and is being reloaded."
        last = self.ok_ts.get(channel)
        if last is None:
            return (
                (A.COLLECTING, f"{name}: waiting for the first data.") if self.connected else (A.NOT_CONNECTED, self.message)
            )
        age = now - last
        if channel in LIVE_CHANNELS and not self.connected:
            return A.STALE, f"{name}: the connection was lost. The last update was {age // 1000} seconds ago."
        if age > MAX_AGE_MS[channel]:
            return A.STALE, f"{name}: last update was {age // 1000} seconds ago."
        return A.VERIFIED, f"{name} is live."
