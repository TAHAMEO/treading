"""The news desk: keeps the calendar, headlines and the look at Binance up to date in the background.

Nothing here can stop a trade by failing: when the calendar cannot be read, the safety gate asks the owner to look at one.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Awaitable, Callable

import httpx
import keyring.errors

from marketmind.core.clock import now_ms
from marketmind.data import binance
from marketmind.news import feeds

log = logging.getLogger("marketmind.desk")
MINUTE = 60
ACCOUNT_SECONDS = 10 * MINUTE


class Desk:
    def __init__(self) -> None:
        self.news = feeds.News()
        self.prices: dict[str, tuple[float, float]] = {}
        self.prices_ts = 0
        self.prices_error = ""
        self.account: binance.Account | None = None
        self.account_error = ""
        self.has_key = False
        self._wake = asyncio.Event()

    async def read_news(self, client: httpx.AsyncClient, wanted: Callable[[], bool]) -> None:
        """The calendar every hour, headlines every 10 minutes, the mood every hour. After a failure it tries again sooner."""
        due = {"calendar": 0.0, "headlines": 0.0, "mood": 0.0}
        clock = asyncio.get_running_loop().time
        while True:
            jobs: dict[str, tuple[Callable[[], Awaitable[None]], int]] = {
                "calendar": (lambda: feeds.read_calendar(client, self.news, now_ms()), 60 * MINUTE),
                "headlines": (lambda: feeds.read_headlines(client, self.news, now_ms()), 10 * MINUTE),
                "mood": (lambda: feeds.read_mood(client, self.news), 60 * MINUTE),
            }
            for name, (run, seconds) in jobs.items():
                if not wanted() or clock() < due[name]:
                    continue
                try:
                    await run()
                    self.news.errors.pop(name, None)
                    due[name] = clock() + seconds
                except Exception as error:
                    self.news.errors[name] = f"Could not be read just now ({type(error).__name__}). Trying again."
                    log.warning("news %s: %s", name, type(error).__name__)
                    due[name] = clock() + 5 * MINUTE
            await asyncio.sleep(5)

    async def read_binance(self, client: httpx.AsyncClient) -> None:
        last = -float(ACCOUNT_SECONDS)
        while True:
            try:
                self.prices = await binance.prices(client)
                self.prices_ts, self.prices_error = now_ms(), ""
            except Exception as error:
                self.prices_error = f"Binance prices could not be read ({type(error).__name__})."
            if self._wake.is_set() or asyncio.get_running_loop().time() - last >= ACCOUNT_SECONDS:
                self._wake.clear()
                last = asyncio.get_running_loop().time()
                await self.read_account(client)
            try:
                await asyncio.wait_for(self._wake.wait(), 15)
            except TimeoutError:
                continue

    async def read_account(self, client: httpx.AsyncClient) -> None:
        try:
            key = await asyncio.to_thread(binance.saved_key)
        except keyring.errors.KeyringError:
            key = None
        self.has_key = key is not None
        if key is None:
            self.account, self.account_error = None, ""
            return
        try:
            self.account = await binance.Reader(client, *key).read()
            self.account_error = ""
        except binance.BinanceError as error:
            self.account, self.account_error = None, str(error)
        except Exception as error:
            self.account, self.account_error = None, f"Binance gave an answer of an unknown form ({type(error).__name__})."

    def look_again(self) -> None:
        """A key was saved or removed."""
        self._wake.set()
