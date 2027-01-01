"""What the app does by itself beside trading: it writes forecasts down, marks them, and does its regular jobs."""

from __future__ import annotations

import asyncio
import json
import sqlite3
from collections.abc import Callable
from typing import TYPE_CHECKING, Any

import numpy as np

from marketmind.core.clock import gold_market_open, now_ms, utc_day
from marketmind.core.types import Availability
from marketmind.data import history
from marketmind.engine import backup, forecasts, keeper, registry, shadow, store
from marketmind.features.volatility import to_series
from marketmind.ledger.ledger import LedgerName
from marketmind.research import prediction, three_way
from marketmind.strategy.score import FRAMES

if TYPE_CHECKING:
    from marketmind.engine.app import Engine

HOUR_MS = 3_600_000
LATE_FRAMES_MS = 90_000
"""How long a forecast or a setup waits for the candles of other timeframes that closed at the same moment."""
MOST_KEPT = 40
LEARN_HOURS = 24 * 330
"""Monthly learning needs about a year of 1-hour candles."""


class Duties:
    def __init__(self, engine: Engine) -> None:
        self.e = engine
        registry.begin(engine.db, now_ms())
        self.keeper = keeper.Keeper(engine.db, self._own_jobs(), now_ms())
        self.forecast_note = ""
        self._next_forecast: dict[str, int] = {}
        self._tasks: set[asyncio.Task[None]] = set()
        self._kept: dict[Any, tuple[tuple[int, int], Any]] = {}

    async def stop(self) -> None:
        for t in self._tasks:
            t.cancel()
        await asyncio.gather(*self._tasks, return_exceptions=True)

    async def read[T](self, name: Any, work: Callable[[sqlite3.Connection], T]) -> T:
        """Sums over the whole forecast record, done beside the screen and only once until something new is written.

        The thread gets a connection of its own, so it can never see half a change or hold one up.
        """
        stamp = self.e.db.execute("SELECT MAX(id), SUM(marked_ts IS NOT NULL) FROM forecasts").fetchone()
        now = (stamp[0] or 0, stamp[1] or 0)
        kept = self._kept.get(name)
        if kept is None or kept[0] != now:

            def beside() -> T:
                db = store.reader(self.e.folder / backup.MAIN)
                try:
                    return work(db)
                finally:
                    db.close()

            kept = (now, await asyncio.to_thread(beside))
            if len(self._kept) >= MOST_KEPT:
                self._kept.clear()
            self._kept[name] = kept
        found: T = kept[1]
        return found

    def issue_forecasts(self, now: int) -> None:
        """Writes the new forecasts down as soon as a 1-hour candle has closed, and marks the ones whose time is over."""
        for symbol, state in self.e.states.items():
            last = next((b for b in reversed(state.bars.get("1h", [])) if b.closed), None)
            if state.inst.simulated or last is None or self._next_forecast.get(symbol) == last.ts:
                continue
            made = last.ts + HOUR_MS
            if state.bars_status("1h", now)[0] is not Availability.VERIFIED:
                continue
            if now < made + LATE_FRAMES_MS and not all(state.frame_ready(f, made) for f in FRAMES if state.bars.get(f)):
                continue
            self._next_forecast[symbol] = last.ts
            closes = {b.ts + HOUR_MS: b.close for b in state.bars["1h"] if b.closed}
            forecasts.mark(self.e.db, symbol, closes, now)
            self._issue(symbol, made, now)

    def _issue(self, symbol: str, made: int, now: int) -> None:
        inst, a = self.e.states[symbol].inst, self.e.analysis(symbol, "1h")
        models = [m for m in (registry.one(self.e.db, registry.CHAMPION), registry.one(self.e.db, registry.CHALLENGER)) if m]
        for name in models if now - made <= forecasts.LATEST_MS else ():
            lines = None
            why = "Not enough candles yet."
            if inst.is_gold and not gold_market_open(made):
                why = "The main gold market is closed."
            elif a is not None:
                market = three_way.market_of(symbol)
                try:
                    learned = registry.body_of(self.e.db, name)
                    lines = three_way.forecast(a.context.s, a.context.frames, market, inst.costs, name, learned)
                    why = "The model could not give a sound answer."
                except registry.RegistryError as error:
                    why = self.forecast_note = str(error)
            if lines:
                forecasts.issue(self.e.db, name, symbol, lines, now)
            else:
                forecasts.decline(self.e.db, name, symbol, made, three_way.HOURS, why, now)

    async def keep(self) -> None:
        while True:
            await asyncio.sleep(5)
            job = None if self.e.settings.jobs_paused or self.e.job["running"] else self.keeper.due(now_ms())
            if job and not self.keeper.running:
                await self.keeper.work(job, now_ms)

    def run(self, name: str) -> None:
        """The owner pressed the button. It runs beside the screen, like the others."""
        job = self.keeper.jobs.get(name)
        if job is None:
            raise ValueError("There is no such job.")
        if self.keeper.running:
            raise ValueError("Another job is running. Wait for it to finish.")
        task = asyncio.create_task(self._work(job))
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)

    async def _work(self, job: keeper.Job) -> None:
        await self.keeper.work(job, now_ms)

    def _own_jobs(self) -> tuple[keeper.Job, ...]:
        return (
            keeper.Job("backup", "Backup", "Copies all your records and checks the copy. The newest 14 stay.",
                       keeper.DAY, self._job_backup),
            keeper.Job("check", "Daily check", "Adds up every account again from its trades and looks for changed records.",
                       keeper.DAY, self._job_check),
            keeper.Job("review", "Weekly review", "Compares forecasts and ideas with their challengers and writes it down.",
                       7 * keeper.DAY, self._job_review),
            keeper.Job("learn", "Monthly learning", "Learns a new forecast table from your downloaded history. It may only "
                       "run beside the old one until you promote it.", 30 * keeper.DAY, self._job_learn),
        )  # fmt: skip

    async def _job_backup(self, now: int) -> str:
        made = await asyncio.to_thread(backup.daily, self.e.folder, now)
        return f"Saved and checked: {made.name}"

    async def _job_check(self, _: int) -> str:
        wrong = [n.value for n in LedgerName if not self.e.ledger.verify(n)]
        if wrong:
            raise ValueError(f"Records were changed outside the app: {', '.join(wrong)}.")
        off = [n.value for n in (LedgerName.PAPER, LedgerName.PRACTICE, LedgerName.CHALLENGE) if not self.e.broker.adds_up(n)]
        if off:
            raise ValueError(f"The trades and the account do not add up: {', '.join(off)}.")
        return "All records are whole, and every account adds up from its trades."

    async def _job_review(self, now: int) -> str:
        body: dict[str, Any] = {
            "forecasts": await self.read("duel", duel),
            "idea": shadow.compare(self.e.db, now),
            "skipped": shadow.skipped(self.e.db),
        }
        self.e.db.execute("INSERT INTO reviews(ts, kind, body) VALUES (?,?,?)", (now, "week", json.dumps(body)))
        ready = body["forecasts"]["ready"] or body["idea"]["ready"]
        return (
            "A challenger has passed its test. Look at it on the Health screen."
            if ready
            else "No challenger has proven itself yet."
        )

    def duel(self) -> dict[str, Any]:
        return duel(self.e.db)

    async def _job_learn(self, now: int) -> str:
        def work() -> dict[str, dict[int, dict[str, Any]]]:
            out = {}
            for symbol, state in self.e.states.items():
                if state.inst.source != "okx":
                    continue
                hourly = history.resample(history.load(self.e.market_db, symbol), "1h")
                if len(hourly) >= LEARN_HOURS:
                    out[three_way.market_of(symbol)] = three_way.tables(to_series(hourly), now)
            return out

        found = await asyncio.to_thread(work)
        if not found:
            return "Nothing to learn from yet. Download a year of history on the Research screen first."
        body: dict[str, Any] = {"horizons": {}}
        for hours in three_way.HOURS:
            h, old = three_way.model()["horizons"][str(hours)], prediction.model()["horizons"][str(hours)]
            tables: dict[str, dict[str, Any]] = {"bigger": {m: np.asarray(x).tolist() for m, x in h["bigger"].items()}}
            tables["range"] = {m: np.asarray(x).tolist() for m, x in old["range"].items()}
            for market, t in found.items():
                tables["bigger"][market], tables["range"][market] = t[hours]["bigger"], t[hours]["range"]
            body["horizons"][str(hours)] = tables
        name = f"local-{utc_day(now)}"
        if self.e.db.execute("SELECT 1 FROM models WHERE id = ?", (name,)).fetchone():
            return "Already learned today."
        rows = {m: t[1]["rows"] for m, t in found.items()}
        about = {
            "name": f"Learned here on {utc_day(now)}", "what": "The same table, learned from the newest prices here.",
            "learned": ", ".join(f"{m}: {n} hours" for m, n in rows.items()), "inputs": "Usual size of the last moves, hour",
            "limits": "Learned from few years. It has to beat the champion live before it may speak.",
        }  # fmt: skip
        registry.add(self.e.db, name, body, about, now)
        return f"Made {name} from {', '.join(found)}. It now has to prove itself.e."


def duel(db: sqlite3.Connection) -> dict[str, Any]:
    """The forecast champion beside its challenger, on the same moments."""
    old, new = registry.one(db, registry.CHAMPION), registry.one(db, registry.CHALLENGER)
    if old is None or new is None:
        return {"champion": old, "challenger": new, "moments": 0, "separate": 0, "days": 0, "lead": None, "low": None,
                "high": None, "ready": False}  # fmt: skip
    since = db.execute("SELECT MAX(since_ts) FROM models WHERE id IN (?,?)", (old, new)).fetchone()[0]
    rows = forecasts.read(db, "state='DONE' AND made_ts >= ? AND model IN (?,?)", (since, old, new))
    found = forecasts.duel(rows, old, new, since)
    enough = found["days"] >= registry.NEED_DAYS and found["separate"] >= registry.NEED_MOMENTS
    return {**found, "champion": old, "challenger": new, "ready": bool(enough and (found["low"] or 0) > 0)}
