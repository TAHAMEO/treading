"""Read-only Binance access: public prices, and the owner's balances, open positions and recent results.

Every request is a GET. A key that is allowed to trade, move or withdraw money is refused before anything else is read.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import logging
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import urlencode

import httpx
import keyring

from marketmind.core.clock import now_ms

log = logging.getLogger("marketmind.binance")
SERVICE = "MarketMind Binance read-only key"
PRICES = "https://data-api.binance.vision"
SPOT = "https://api.binance.com"
FUTURES = "https://fapi.binance.com"
PAIRS = {"BTC-PERP": "BTCUSDT", "ETH-PERP": "ETHUSDT", "XAU-PERP": "PAXGUSDT"}
"""PAXG is a coin backed by one ounce of gold. It trades close to gold, not exactly at it."""
HARMLESS = {"ipRestrict", "enableReading", "enableFixReadOnly"}
"""The only permissions a key may have. Anything else, also one that Binance adds in the future, means refused."""
DAY = 86_400_000


class BinanceError(RuntimeError):
    """Safe to show the owner."""


@dataclass(slots=True)
class Account:
    checked_ts: int = 0
    balances: list[dict[str, Any]] = field(default_factory=list)
    positions: list[dict[str, Any]] = field(default_factory=list)
    results: list[dict[str, Any]] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)


async def prices(client: httpx.AsyncClient) -> dict[str, tuple[float, float]]:
    """Best buy and sell price of each pair, by the app's own market name."""
    names = json.dumps(list(PAIRS.values()), separators=(",", ":"))
    r = await client.get(f"{PRICES}/api/v3/ticker/bookTicker", params={"symbols": names}, timeout=10)
    r.raise_for_status()
    found = {x["symbol"]: (float(x["bidPrice"]), float(x["askPrice"])) for x in r.json()}
    return {ours: found[theirs] for ours, theirs in PAIRS.items() if theirs in found}


def sign(secret: str, params: dict[str, Any]) -> str:
    query = urlencode(params)
    return f"{query}&signature={hmac.new(secret.encode(), query.encode(), hashlib.sha256).hexdigest()}"


def saved_key() -> tuple[str, str] | None:
    stored = keyring.get_password(SERVICE, "key")
    if not stored:
        return None
    key, _, secret = stored.partition(":")
    return key, secret


def save_key(key: str, secret: str) -> None:
    keyring.set_password(SERVICE, "key", f"{key}:{secret}")


def forget_key() -> None:
    if saved_key():
        keyring.delete_password(SERVICE, "key")


class Reader:
    def __init__(self, client: httpx.AsyncClient, key: str, secret: str) -> None:
        self.client, self.key, self._secret = client, key, secret

    async def _get(self, base: str, path: str, **params: Any) -> Any:
        query = sign(self._secret, {**params, "recvWindow": 5000, "timestamp": now_ms()})
        try:
            r = await self.client.get(f"{base}{path}?{query}", headers={"X-MBX-APIKEY": self.key}, timeout=15)
        except httpx.HTTPError as error:
            # The address holds the signature, so the error itself is never shown or logged.
            raise BinanceError(f"Binance could not be reached ({type(error).__name__}).") from None
        if r.status_code == 451:
            raise BinanceError("Binance does not serve the country this computer connects from.")
        try:
            body = r.json()
        except ValueError:
            raise BinanceError(f"Binance gave an answer that cannot be read (code {r.status_code}).") from None
        if r.status_code >= 400:
            code = body.get("code") if isinstance(body, dict) else None
            known = {
                -1021: "Your computer's clock is wrong. Turn on automatic time, then try again.",
                -1022: "The secret does not belong to this key.",
                -2014: "That is not a Binance key.",
                -2015: "Binance does not accept this key. It may be deleted, or tied to another internet address.",
            }
            raise BinanceError(known.get(code or 0, f"Binance refused the request (code {code or r.status_code})."))
        return body

    async def check_permissions(self) -> None:
        rights = await self._get(SPOT, "/sapi/v1/account/apiRestrictions")
        if not isinstance(rights, dict) or rights.get("enableReading") is not True:
            raise BinanceError("This key may not read your account.")
        # A permission counts as off only when Binance says plainly that it is.
        extra = sorted(k for k, v in rights.items() if k not in HARMLESS and k != "createTime" and v is not False)
        if extra:
            raise BinanceError(
                "This key can do more than read, so MarketMind refused it. On Binance, make a key with only "
                f'"Enable Reading" ticked. Still switched on: {", ".join(extra)}.'
            )

    async def read(self) -> Account:
        await self.check_permissions()
        now = now_ms()
        out = Account(checked_ts=now)
        spot = await self._get(SPOT, "/api/v3/account", omitZeroBalances="true")
        for b in spot.get("balances", []):
            free, locked = float(b["free"]), float(b["locked"])
            if free + locked > 0:
                out.balances.append({"asset": str(b["asset"])[:20], "free": free, "locked": locked})
        try:
            for p in await self._get(FUTURES, "/fapi/v3/positionRisk"):
                size = float(p["positionAmt"])
                if size:
                    out.positions.append(
                        {
                            "symbol": str(p["symbol"])[:30], "side": "long" if size > 0 else "short", "size": abs(size),
                            "entry": float(p["entryPrice"]), "price": float(p.get("markPrice") or 0),
                            "result": float(p.get("unRealizedProfit") or 0),
                            "closed_by_force_at": float(p.get("liquidationPrice") or 0),
                        }
                    )  # fmt: skip
            rows = await self._get(FUTURES, "/fapi/v1/income", startTime=now - 90 * DAY, limit=1000)
            kinds = ("REALIZED_PNL", "COMMISSION", "FUNDING_FEE")
            out.results = [
                {"ts": int(r["time"]), "symbol": str(r["symbol"])[:30], "kind": r["incomeType"], "amount": float(r["income"]),
                 "asset": str(r["asset"])[:20]}
                for r in rows if r.get("incomeType") in kinds
            ]  # fmt: skip
        except (BinanceError, KeyError, TypeError, ValueError) as error:
            text = str(error) if isinstance(error, BinanceError) else "The answer had an unknown form."
            out.notes.append(f"Futures could not be read. {text}")
        return out
