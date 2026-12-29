"""OKX public market data. No account, no key, no orders: only public addresses are used."""

from __future__ import annotations

import asyncio
import json
import logging
from typing import Any

import httpx
import websockets

from marketmind.core.clock import now_ms
from marketmind.core.types import TIMEFRAMES, Bar, Liquidation, Trade
from marketmind.engine.market import MarketState

log = logging.getLogger("marketmind.okx")
REST = "https://www.okx.com"
SOCKET = "wss://ws.okx.com:443/ws/v5/public"
BAR_NAMES = {"1m": "1m", "5m": "5m", "15m": "15m", "30m": "30m", "1h": "1H", "2h": "2H", "4h": "4H", "1d": "1Dutc"}

QUIET_SECONDS = 3
"""These markets change many times a second, so three silent seconds already deserve a question, answered in three more."""
MAX_WAIT = 3.0
FIRST_BARS = 300
ALL_BARS = 900
MORE = {"1h": 1500, "30m": 5000}
"""Longer pasts: 3-hour candles are built from 1-hour ones, and the scorer looks at 30-minute ones."""
FILL_EVERY_MS = 700
FILL_TRIES = 6


class OkxError(RuntimeError):
    pass


def parse_bar(row: list[str]) -> Bar:
    return Bar(int(row[0]), float(row[1]), float(row[2]), float(row[3]), float(row[4]), float(row[6]), closed=row[8] == "1")


def parse_trade(row: dict[str, Any], contract: float) -> Trade:
    if row["side"] not in ("buy", "sell"):
        raise OkxError("unknown trade side")
    return Trade(int(row["tradeId"]), int(row["ts"]), float(row["px"]), float(row["sz"]) * contract, row["side"] == "buy")


def parse_levels(rows: list[list[str]], contract: float) -> list[tuple[float, float]]:
    return [(float(r[0]), float(r[1]) * contract) for r in rows]


def parse_liquidations(data: list[dict[str, Any]], contract: float) -> list[Liquidation]:
    rows = [
        Liquidation(int(d["ts"]), float(d["bkPx"]), float(d["sz"]) * contract, d["posSide"] == "long" or (
            d["posSide"] == "net" and d["side"] == "sell"))
        for group in data for d in group.get("details", [])
    ]  # fmt: skip
    return sorted(rows, key=lambda x: x.ts)


class OkxRest:
    def __init__(self, client: httpx.AsyncClient) -> None:
        self.client = client

    async def get(self, path: str, **params: str | int) -> list[Any]:
        response = await self.client.get(REST + path, params=params, timeout=15)
        response.raise_for_status()
        body = response.json()
        if body.get("code") != "0":
            raise OkxError(f"OKX refused the request: {body.get('msg') or body.get('code')}")
        return list(body["data"])

    async def bars(self, venue: str, timeframe: str, count: int) -> list[Bar]:
        rows = await self.get("/api/v5/market/candles", instId=venue, bar=BAR_NAMES[timeframe], limit=min(count, 300))
        while rows and len(rows) < count:
            older = await self.get(
                "/api/v5/market/history-candles", instId=venue, bar=BAR_NAMES[timeframe], after=rows[-1][0], limit=300
            )
            if not older:
                break
            rows += older
        return [parse_bar(r) for r in reversed(rows)]

    async def bars_before(self, venue: str, timeframe: str, before_ts: int) -> list[Bar]:
        rows = await self.get(
            "/api/v5/market/history-candles", instId=venue, bar=BAR_NAMES[timeframe], after=before_ts, limit=300
        )
        return [parse_bar(r) for r in reversed(rows)]


class OkxFeed:
    """Feeds one MarketState. Any gap or error drops the book, then reconnects from a new snapshot."""

    def __init__(self, state: MarketState, rest: OkxRest) -> None:
        self.state = state
        self.rest = rest
        self.venue = state.inst.venue_symbol
        self.contract = float(state.inst.contract_size)
        self.waiting: list[tuple[int, Trade]] = []
        self.fill_tries, self.fill_due = 0, 0
        self.filled: set[str] = set()

    async def run(self) -> None:
        await asyncio.gather(self._socket_loop(), self._bars_loop(), self._slow_loop())

    # --- live socket -----------------------------------------------------------------------------
    async def _socket_loop(self) -> None:
        delay = 1.0
        while True:
            started = now_ms()
            try:
                await self._socket_once()
                reason = "The connection closed."
            except asyncio.CancelledError:
                raise
            except Exception as error:
                reason = f"Cannot reach OKX ({type(error).__name__}). Trying again."
                log.warning("okx socket %s: %s: %s", self.venue, type(error).__name__, error)
            self.state.lost_connection(reason)
            delay = 1.0 if now_ms() - started > 60_000 else min(delay * 1.5, MAX_WAIT)
            await asyncio.sleep(delay)

    async def _socket_once(self) -> None:
        async with websockets.connect(SOCKET, open_timeout=8, close_timeout=1, max_size=2**23) as ws:
            channels = [{"channel": c, "instId": self.venue} for c in ("books", "trades")]
            self.waiting, self.fill_tries, self.fill_due = [], 0, 0
            await ws.send(json.dumps({"op": "subscribe", "args": channels}))
            await self._fill_trades()
            self.state.connected = True
            self.state.message = "Connected."
            while True:
                try:
                    raw = await asyncio.wait_for(ws.recv(), QUIET_SECONDS)
                except TimeoutError:
                    await ws.send("ping")
                    try:
                        raw = await asyncio.wait_for(ws.recv(), QUIET_SECONDS)
                    except TimeoutError:
                        # Said before the goodbye below, which a dead line would hold up.
                        self.state.lost_connection("OKX went silent. Trying again.")
                        raise
                if raw != "pong" and not self.handle(json.loads(raw)):
                    log.info("okx %s: book needs a new snapshot", self.venue)
                    return
                if self.waiting and now_ms() >= self.fill_due:
                    await self._fill_trades()

    async def _fill_trades(self) -> None:
        """Join the exchange's list of recent trades to the live ones. The list runs a moment behind, so this may repeat."""
        rows = await self.rest.get("/api/v5/market/trades", instId=self.venue, limit=500)
        trades = sorted((parse_trade(r, self.contract) for r in rows), key=lambda t: t.id)
        flow = self.state.flow
        if trades and flow.last_id >= 0 and trades[0].id > flow.last_id + 1:
            flow.reset()
        for t in trades:
            flow.add(t)
        self.fill_tries += 1
        self.fill_due = now_ms() + FILL_EVERY_MS
        hole = bool(self.waiting) and self.waiting[0][0] != flow.last_id + 1 and self.waiting[0][1].id > flow.last_id
        if hole and self.fill_tries >= FILL_TRIES:
            log.warning("okx %s: some trades are missing, so the running delta starts again", self.venue)
            flow.reset()
            flow.last_id = self.waiting[0][0] - 1
        waiting, self.waiting = self.waiting, []
        for first, t in waiting:
            self._live_trade(first, t)

    def _live_trade(self, first: int, t: Trade) -> None:
        """One live message can stand for several numbered trades, `first` to `t.id`. A hole in the numbers must be filled."""
        flow = self.state.flow
        if self.waiting or (flow.last_id >= 0 and flow.last_id + 1 != first and flow.last_id < t.id):
            self.waiting.append((first, t))
            return
        if flow.add(t):
            self.fill_tries = 0
            self.state.trade_into_bars(t)

    def handle(self, message: dict[str, Any]) -> bool:
        """Apply one message. Returns False when the book must be reloaded."""
        if message.get("event") == "error":
            raise OkxError(str(message.get("msg")))
        data, channel = message.get("data"), message.get("arg", {}).get("channel")
        if not data:
            return True
        state = self.state
        if channel == "trades":
            for row in data:
                t = parse_trade(row, self.contract)
                self._live_trade(t.id - int(row.get("count", 1)) + 1, t)
            return True
        if channel != "books":
            return True
        for d in data:
            bids, asks = parse_levels(d["bids"], self.contract), parse_levels(d["asks"], self.contract)
            seq, ts = int(d["seqId"]), int(d["ts"])
            if message.get("action") == "snapshot":
                ok = state.book.snapshot(seq, ts, bids, asks)
            else:
                ok = state.book.update(int(d["prevSeqId"]), seq, ts, bids, asks)
            if not ok:
                return False
        state.quote_from_book()
        state.ok_ts["trades"] = state.book.ts
        return True

    # --- candles and slower data -------------------------------------------------------------------
    async def _bars_loop(self) -> None:
        due = dict.fromkeys(BAR_NAMES, 0)
        # All charts are ready after one round trip. Their older part follows.
        await asyncio.gather(*(self._first_bars(name) for name in BAR_NAMES))
        while True:
            now = now_ms()
            for name in BAR_NAMES:
                step = TIMEFRAMES[name]
                if now < due[name]:
                    continue
                try:
                    count = self._missing(name, now)
                    self.state.merge_bars(name, await self.rest.bars(self.venue, name, count), now)
                    due[name] = min(now + 30_000, now - now % step + step + 1500)
                except (httpx.HTTPError, OkxError, ValueError, KeyError, IndexError) as error:
                    log.warning("okx candles %s %s: %s", self.venue, name, error)
                    due[name] = now + 5000
            await asyncio.sleep(0.5)

    def _missing(self, timeframe: str, now: int) -> int:
        closed = self.state.closed_bars(timeframe)
        full = MORE.get(timeframe, ALL_BARS)
        if len(closed) < full - 10 and timeframe not in self.filled:
            self.filled.add(timeframe)
            return full
        behind = (now - closed[-1].ts) // TIMEFRAMES[timeframe] if closed else full
        return max(3, min(int(behind) + 2, full))

    async def _first_bars(self, timeframe: str) -> None:
        try:
            now = now_ms()
            count = FIRST_BARS if not self.state.bars.get(timeframe) else self._missing(timeframe, now)
            self.state.merge_bars(timeframe, await self.rest.bars(self.venue, timeframe, count), now)
        except (httpx.HTTPError, OkxError, ValueError, KeyError, IndexError) as error:
            log.warning("okx candles %s %s: %s", self.venue, timeframe, error)

    async def _slow_loop(self) -> None:
        while True:
            for channel, load in (
                ("open_interest", self._load_open_interest),
                ("funding", self._load_funding),
                ("liquidations", self._load_liquidations),
            ):
                try:
                    await load()
                    self.state.ok_ts[channel] = now_ms()
                except (httpx.HTTPError, OkxError, ValueError, KeyError, IndexError) as error:
                    log.warning("okx %s %s: %s", channel, self.venue, error)
            await asyncio.sleep(20)

    async def _load_open_interest(self) -> None:
        state = self.state
        if not state.open_interest:
            rows = await self.rest.get(
                "/api/v5/rubik/stat/contracts/open-interest-history", instId=self.venue, period="5m", limit=100
            )
            state.open_interest.extend((int(r[0]), float(r[2])) for r in reversed(rows))
        row = (await self.rest.get("/api/v5/public/open-interest", instType="SWAP", instId=self.venue))[0]
        point = (int(row["ts"]), float(row["oiCcy"]))
        if not state.open_interest or point[0] > state.open_interest[-1][0]:
            state.open_interest.append(point)

    async def _load_funding(self) -> None:
        row = (await self.rest.get("/api/v5/public/funding-rate", instId=self.venue))[0]
        self.state.funding_rate = float(row["fundingRate"])
        self.state.funding_next_ts = int(row["fundingTime"])

    async def _load_liquidations(self) -> None:
        data = await self.rest.get(
            "/api/v5/public/liquidation-orders",
            instType="SWAP", uly=self.venue.removesuffix("-SWAP"), state="filled",
        )  # fmt: skip
        known = {(x.ts, x.price, x.qty) for x in self.state.liquidations}
        for x in parse_liquidations(data, self.contract):
            if (x.ts, x.price, x.qty) not in known:
                self.state.liquidations.append(x)
