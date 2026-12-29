"""Real price history for research: download, check, store, and fingerprint."""

from __future__ import annotations

import asyncio
import hashlib
import sqlite3
from collections.abc import Callable, Sequence
from dataclasses import asdict, dataclass
from itertools import pairwise
from typing import Any

import httpx

from marketmind.core.types import TIMEFRAMES, Bar
from marketmind.data.okx import OkxError, OkxRest
from marketmind.engine.market import MarketState

SCHEMA = """
CREATE TABLE IF NOT EXISTS history(
  symbol TEXT NOT NULL, ts INTEGER NOT NULL, open REAL NOT NULL, high REAL NOT NULL, low REAL NOT NULL,
  close REAL NOT NULL, volume REAL NOT NULL, PRIMARY KEY(symbol, ts)) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS chart_bars(
  symbol TEXT NOT NULL, timeframe TEXT NOT NULL, ts INTEGER NOT NULL, open REAL NOT NULL, high REAL NOT NULL,
  low REAL NOT NULL, close REAL NOT NULL, volume REAL NOT NULL, PRIMARY KEY(symbol, timeframe, ts)) WITHOUT ROWID;
"""
BASE = "15m"
STEP = TIMEFRAMES[BASE]
PAGE = 300
MAX_CATCH_UP = 280
MAX_HISTORY_MS = 3 * 365 * 86_400_000


@dataclass(frozen=True, slots=True)
class DataCheck:
    bars: int
    first_ts: int
    last_ts: int
    missing: int
    broken: int
    jumps: int
    fingerprint: str
    usable: bool
    summary: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def check(bars: Sequence[Bar]) -> DataCheck:
    """Counts problems. Data with broken candles or more than 0.1% missing is refused for research."""
    if not bars:
        return DataCheck(0, 0, 0, 0, 0, 0, "", False, "No history has been downloaded.")
    digest = hashlib.sha256()
    for b in bars:
        digest.update(f"{b.ts},{b.open!r},{b.high!r},{b.low!r},{b.close!r},{b.volume!r}\n".encode())
    pairs = list(pairwise(bars))
    out_of_order = sum(b.ts <= a.ts or (b.ts - a.ts) % STEP != 0 for a, b in pairs)
    missing = sum(max(0, (b.ts - a.ts) // STEP - 1) for a, b in pairs)
    broken = sum(not b.is_valid() for b in bars) + out_of_order
    jumps = sum(abs(b.open - a.close) > 0.02 * a.close for a, b in pairs)
    usable = broken == 0 and missing <= len(bars) * 0.001 and len(bars) >= 5000
    if usable:
        summary = "Passed: candles are in order, complete and possible."
    elif len(bars) < 5000:
        summary = "Too little history to test on."
    else:
        summary = f"Failed: {broken} broken and {missing} missing candles."
    return DataCheck(len(bars), bars[0].ts, bars[-1].ts, missing, broken, jumps, digest.hexdigest()[:16], usable, summary)


def load(db: sqlite3.Connection, symbol: str) -> list[Bar]:
    rows = db.execute(
        "SELECT ts, open, high, low, close, volume FROM history WHERE symbol = ? ORDER BY ts", (symbol,)
    ).fetchall()
    return [Bar(*r) for r in rows]


def stored(db: sqlite3.Connection, symbol: str) -> tuple[int, int | None, int | None]:
    """How many candles are kept, and the first and last of them."""
    row = db.execute("SELECT COUNT(*), MIN(ts), MAX(ts) FROM history WHERE symbol = ?", (symbol,)).fetchone()
    return row[0], row[1], row[2]


def store(db: sqlite3.Connection, symbol: str, bars: Sequence[Bar]) -> None:
    db.executemany(
        "INSERT OR REPLACE INTO history VALUES (?,?,?,?,?,?,?)",
        [(symbol, b.ts, b.open, b.high, b.low, b.close, b.volume) for b in bars if b.closed],
    )
    db.commit()


def remember(db: sqlite3.Connection, state: MarketState) -> None:
    """Keeps the closed chart candles that were not kept yet. The caller saves."""
    symbol = state.inst.symbol
    for timeframe in state.bars:
        rows = state.closed_bars(timeframe)
        if not rows:
            continue
        last = db.execute(
            "SELECT MAX(ts) FROM chart_bars WHERE symbol = ? AND timeframe = ?", (symbol, timeframe)
        ).fetchone()[0]
        first = db.execute(
            "SELECT MIN(ts) FROM chart_bars WHERE symbol = ? AND timeframe = ?", (symbol, timeframe)
        ).fetchone()[0]
        new = [b for b in rows if last is None or b.ts > last or b.ts < first]
        if new:
            db.executemany(
                "INSERT OR REPLACE INTO chart_bars VALUES (?,?,?,?,?,?,?,?)",
                [(symbol, timeframe, b.ts, b.open, b.high, b.low, b.close, b.volume) for b in new],
            )
            db.execute(
                "DELETE FROM chart_bars WHERE symbol = ? AND timeframe = ? AND ts < ?", (symbol, timeframe, rows[0].ts)
            )


def recall(db: sqlite3.Connection, state: MarketState, now: int) -> None:
    """Chart candles from the last run. Anything too old to be joined up in one go, or with a hole, is left out."""
    for timeframe, step in TIMEFRAMES.items():
        rows = [
            Bar(*r)
            for r in db.execute(
                "SELECT ts, open, high, low, close, volume FROM chart_bars WHERE symbol = ? AND timeframe = ? ORDER BY ts",
                (state.inst.symbol, timeframe),
            )
        ]
        whole = all(b.ts - a.ts == step for a, b in pairwise(rows))
        if rows and whole and (now - rows[-1].ts) // step < MAX_CATCH_UP:
            state.merge_bars(timeframe, rows, now)


def resample(bars: Sequence[Bar], timeframe: str) -> list[Bar]:
    """Bigger candles from 15-minute ones. A candle with any part missing is left out."""
    step = TIMEFRAMES[timeframe]
    if step == STEP:
        return list(bars)
    need, out, group = step // STEP, [], list[Bar]()
    for b in [*bars, None]:
        if group and (b is None or b.ts // step != group[0].ts // step):
            if len(group) == need:
                out.append(
                    Bar(
                        group[0].ts, group[0].open, max(g.high for g in group), min(g.low for g in group),
                        group[-1].close, sum(g.volume for g in group),
                    )
                )  # fmt: skip
            group = []
        if b is not None:
            group.append(b)
    return out


async def download(
    rest: OkxRest, db: sqlite3.Connection, symbol: str, venue: str, now: int, progress: Callable[[str], None]
) -> DataCheck:
    """Fetch what is missing, up to three years back. Safe to stop and repeat."""
    listed = int((await rest.get("/api/v5/public/instruments", instType="SWAP", instId=venue))[0]["listTime"])
    newest = now - now % STEP
    first = max(listed - listed % STEP, newest - MAX_HISTORY_MS)
    span = PAGE * STEP

    def missing_pages() -> list[int]:
        have = {r[0] for r in db.execute("SELECT ts FROM history WHERE symbol = ?", (symbol,))}
        pages = range(newest + STEP, first, -span)
        return [c for c in pages if any(t not in have for t in range(max(c - span, first), min(c, newest), STEP))]

    # Reading a hundred thousand candles takes a moment, so it happens beside the live prices, not in their way.
    cursors = await asyncio.to_thread(missing_pages)
    limit, done = asyncio.Semaphore(6), 0

    async def one(cursor: int) -> None:
        nonlocal done
        async with limit:
            rows = await _page(rest, venue, cursor)
            await asyncio.sleep(0.6)
        store(db, symbol, [b for b in rows if b.ts >= first])
        done += 1
        progress(f"Downloading: {done * 100 // len(cursors)}%")

    await asyncio.gather(*(one(c) for c in cursors))
    return await asyncio.to_thread(lambda: check(load(db, symbol)))


async def _page(rest: OkxRest, venue: str, cursor: int) -> list[Bar]:
    for attempt in range(5):
        try:
            return await rest.bars_before(venue, BASE, cursor)
        except (httpx.HTTPError, OkxError):
            if attempt == 4:
                raise
            await asyncio.sleep(1.5 * (attempt + 1))
    raise AssertionError("unreachable")
