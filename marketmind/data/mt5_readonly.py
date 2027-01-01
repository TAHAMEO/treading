"""Read-only MetaTrader 5 access. This is the only file allowed to import the MetaTrader5 package.

Only the functions listed in _Terminal are ever called. An account that is allowed to trade is refused:
the owner must log in with the investor (read-only) password.
"""

from __future__ import annotations

import asyncio
import importlib
import logging
import re
from collections.abc import Callable, Sequence
from dataclasses import replace
from decimal import Decimal
from typing import Any, Protocol, cast

import keyring

from marketmind.core.clock import now_ms
from marketmind.core.types import TIMEFRAMES, Bar, Quote
from marketmind.engine.market import BUILT_FROM, MarketState
from marketmind.research.journal import OwnTrade

log = logging.getLogger("marketmind.mt5")
SERVICE = "MarketMind MT5 investor password"
HALF_HOUR = 1_800_000
YEARS_BACK = 3
BUY, SELL = 0, 1


class _Terminal(Protocol):
    TIMEFRAME_M1: int
    TIMEFRAME_M5: int
    TIMEFRAME_M15: int
    TIMEFRAME_M30: int
    TIMEFRAME_H1: int
    TIMEFRAME_H2: int
    TIMEFRAME_H4: int
    TIMEFRAME_D1: int

    def initialize(self, **options: Any) -> bool: ...
    def shutdown(self) -> None: ...
    def last_error(self) -> Any: ...
    def account_info(self) -> Any: ...
    def symbol_info(self, symbol: str) -> Any: ...
    def symbol_info_tick(self, symbol: str) -> Any: ...
    def symbols_get(self, group: str) -> Sequence[Any] | None: ...
    def positions_get(self) -> Sequence[Any] | None: ...
    def history_deals_get(self, date_from: int, date_to: int) -> Sequence[Any] | None: ...
    def symbol_select(self, symbol: str, enable: bool) -> bool: ...
    def copy_rates_from_pos(self, symbol: str, timeframe: int, start: int, count: int) -> Sequence[Any] | None: ...


class Mt5Error(RuntimeError):
    """Safe to show the owner."""


def load_terminal() -> _Terminal:
    try:
        return cast(_Terminal, importlib.import_module("MetaTrader5"))
    except ImportError:
        raise Mt5Error("MetaTrader 5 works only on Windows with the MT5 app installed.") from None


def same_market(wanted: str, names: Sequence[str]) -> str | None:
    """Brokers add letters to a name: Exness calls gold XAUUSDm on a standard account and XAUUSDc on a cent account."""
    fits = [n for n in names if re.fullmatch(re.escape(wanted) + r"[a-z]{0,4}|" + re.escape(wanted) + r"[.#_+-]\w{0,6}", n)]
    return min(fits, key=lambda n: (len(n), n), default=None)


def finished(deals: Sequence[Any], offset: int) -> list[OwnTrade]:
    """Whole trades from single deals. A trade counts once everything that was opened is closed again."""
    groups: dict[int, list[Any]] = {}
    for d in deals:
        if d.type in (BUY, SELL) and d.position_id:
            groups.setdefault(int(d.position_id), []).append(d)
    out = []
    for rows in groups.values():
        rows.sort(key=lambda d: d.time_msc)
        ins, outs = [d for d in rows if d.entry == 0], [d for d in rows if d.entry in (1, 3)]
        size, closed = sum(d.volume for d in ins), sum(d.volume for d in outs)
        if not ins or not outs or len(ins) + len(outs) < len(rows) or abs(size - closed) > 1e-9:
            continue
        net = sum(d.profit + d.commission + d.swap + d.fee for d in rows)
        out.append(
            OwnTrade(
                int(ins[0].time_msc) - offset, int(outs[-1].time_msc) - offset, str(ins[0].symbol).upper()[:30],
                "long" if ins[0].type == BUY else "short", round(float(size), 8),
                float(sum(d.price * d.volume for d in ins) / size), float(sum(d.price * d.volume for d in outs) / closed),
                None, round(float(net), 8),
            )
        )  # fmt: skip
    return out


class Mt5Feed:
    def __init__(
        self, state: MarketState, login: int, server: str, symbol: str,
        keep: Callable[[list[OwnTrade]], object] | None = None, terminal: _Terminal | None = None,
    ) -> None:  # fmt: skip
        self.keep = keep
        self.state = state
        self.login, self.server, self.symbol = login, server, symbol
        self.terminal = terminal
        self.offset: int | None = None
        self.last_tick: tuple[int, float, float] | None = None

    def connect(self) -> None:
        t = self.terminal = self.terminal or load_terminal()
        password = keyring.get_password(SERVICE, str(self.login))
        if not password:
            raise Mt5Error("Save your MT5 investor password first, under Connections.")
        if not t.initialize(login=self.login, password=password, server=self.server, timeout=20_000):
            raise Mt5Error("MT5 did not accept the login. Check the account number, server and investor password.")
        account = t.account_info()
        if account is None:
            t.shutdown()
            raise Mt5Error("MT5 gave no account details.")
        if account.trade_allowed is not False:
            t.shutdown()
            raise Mt5Error("This password can place trades, so MarketMind refused it. Use the investor (read-only) password.")
        info = t.symbol_info(self.symbol) if t.symbol_select(self.symbol, True) else None
        if info is None:
            other = same_market(self.symbol, [str(x.name) for x in t.symbols_get(f"*{self.symbol}*") or ()])
            if other and t.symbol_select(other, True):
                self.symbol, info = other, t.symbol_info(other)
        if info is None:
            t.shutdown()
            raise Mt5Error(f"Your broker has no symbol named {self.symbol}. Copy the exact name from MT5.")
        self.state.inst = replace(
            self.state.inst,
            contract_size=Decimal(str(info.trade_contract_size)),
            volume_step=Decimal(str(info.volume_step)),
            min_volume=Decimal(str(info.volume_min)),
            max_volume=Decimal(str(info.volume_max)),
            tick=Decimal(str(info.point)),
            decimals=int(info.digits),
        )

    def poll_tick(self, now: int) -> None:
        """Broker times are in the broker's own time zone. The shift is learned from a price that just changed."""
        tick = cast(_Terminal, self.terminal).symbol_info_tick(self.symbol)
        if tick is None or not (0 < tick.bid <= tick.ask):
            return
        key = (int(tick.time_msc), float(tick.bid), float(tick.ask))
        if self.last_tick is not None and key != self.last_tick:
            shift = round((key[0] - now) / HALF_HOUR) * HALF_HOUR
            if abs(key[0] - shift - now) <= 60_000:
                self.offset = shift
        self.last_tick = key
        if self.offset is None:
            self.state.message = "Connected. Waiting for the price to move."
            return
        ts = key[0] - self.offset
        self.state.quote = Quote(Decimal(str(tick.bid)), Decimal(str(tick.ask)), ts)
        self.state.ok_ts["quote"] = ts

    def poll_bars(self, timeframe: str, now: int) -> None:
        if self.offset is None:
            return
        t = cast(_Terminal, self.terminal)
        code = {
            "1m": t.TIMEFRAME_M1, "5m": t.TIMEFRAME_M5, "15m": t.TIMEFRAME_M15,
            "30m": t.TIMEFRAME_M30, "1h": t.TIMEFRAME_H1, "2h": t.TIMEFRAME_H2, "4h": t.TIMEFRAME_H4, "1d": t.TIMEFRAME_D1,
        }[timeframe]  # fmt: skip
        count = (6000 if timeframe == "30m" else 1500) if not self.state.bars.get(timeframe) else 5
        rows = t.copy_rates_from_pos(self.symbol, code, 0, count)
        if rows is None or len(rows) == 0:
            raise Mt5Error("MT5 returned no candles.")
        step = TIMEFRAMES[timeframe]
        bars = []
        for r in rows:
            ts = int(r["time"]) * 1000 - self.offset
            bars.append(
                Bar(
                    ts, float(r["open"]), float(r["high"]), float(r["low"]), float(r["close"]),
                    float(r["tick_volume"]), closed=ts + step <= now,
                )
            )  # fmt: skip
        self.state.merge_bars(timeframe, bars, now)

    def read_account(self) -> None:
        """Balance and open positions. The owner's name and account number are left out on purpose."""
        t = cast(_Terminal, self.terminal)
        a = t.account_info()
        if a is None:
            raise Mt5Error("MT5 gave no account details.")
        self.state.account = {
            "broker": str(a.company)[:60], "currency": str(a.currency)[:10], "balance": float(a.balance),
            "equity": float(a.equity), "margin_level": float(a.margin_level) or None, "symbol": self.symbol,
            "positions": [
                {"symbol": str(p.symbol)[:30], "side": "long" if p.type == BUY else "short", "size": float(p.volume),
                 "entry": float(p.price_open), "price": float(p.price_current), "stop": float(p.sl) or None,
                 "result": float(p.profit) + float(p.swap)}
                for p in t.positions_get() or ()
            ],
        }  # fmt: skip

    def past_trades(self, now: int) -> list[OwnTrade]:
        if self.offset is None:
            return []
        until = (now + self.offset) // 1000 + 86_400
        deals = cast(_Terminal, self.terminal).history_deals_get(until - YEARS_BACK * 366 * 86_400, until)
        return finished(deals or (), self.offset)

    async def run(self) -> None:
        while True:
            try:
                await asyncio.to_thread(self.connect)
                self.state.connected = True
                self.state.message = f"Connected to MT5, read-only. Gold is called {self.symbol} there."
                await self._poll()
            except asyncio.CancelledError:
                raise
            except Exception as error:
                text = str(error) if isinstance(error, Mt5Error) else f"MT5 stopped answering ({type(error).__name__})."
                self.state.lost_connection(text)
                log.warning("mt5: %s", text)
            await asyncio.sleep(30)

    async def _poll(self) -> None:
        due = {name: 0 for name in TIMEFRAMES if name not in BUILT_FROM}
        account_due = trades_due = 0
        while True:
            now = now_ms()
            await asyncio.to_thread(self.poll_tick, now)
            for name, when in due.items():
                if now >= when:
                    await asyncio.to_thread(self.poll_bars, name, now)
                    due[name] = now + (10_000 if self.offset is not None else 0)
            if now >= account_due:
                await asyncio.to_thread(self.read_account)
                account_due = now + 10_000
            if self.keep and self.offset is not None and now >= trades_due:
                self.keep(await asyncio.to_thread(self.past_trades, now))
                trades_due = now + 600_000
            await asyncio.sleep(0.5)
