"""Jobs that the app does by itself: backup, daily check, weekly review, monthly learning. One at a time, never in the cloud.

They only run while the app is open. A job that was missed because the computer was off runs soon after the next start.
"""

from __future__ import annotations

import logging
import sqlite3
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any

log = logging.getLogger("marketmind.keeper")
MINUTE, HOUR, DAY = 60_000, 3_600_000, 86_400_000
FIRST_WAIT = 2 * MINUTE
"""After a start the prices and the screen come first."""
LONGEST_WAIT = 6 * HOUR
SCHEMA = """
CREATE TABLE IF NOT EXISTS jobs(
  name TEXT PRIMARY KEY, due_ts INTEGER NOT NULL, started_ts INTEGER, ended_ts INTEGER, good_ts INTEGER,
  note TEXT NOT NULL DEFAULT '', fails INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS reviews(
  id INTEGER PRIMARY KEY AUTOINCREMENT, ts INTEGER NOT NULL, kind TEXT NOT NULL, body TEXT NOT NULL);
"""


@dataclass(frozen=True, slots=True)
class Job:
    name: str
    title: str
    what: str
    every_ms: int
    run: Callable[[int], Awaitable[str]]
    """Does the work and returns one line about what came out."""


class Keeper:
    def __init__(self, db: sqlite3.Connection, jobs: tuple[Job, ...], now: int) -> None:
        self.db = db
        self.jobs = {j.name: j for j in jobs}
        self.running = ""
        db.executemany("INSERT OR IGNORE INTO jobs(name, due_ts) VALUES (?,?)", [(j, now + FIRST_WAIT) for j in self.jobs])
        # A job cut off by a crash or a shutdown is done again, and nothing starts in the first minutes.
        db.execute("UPDATE jobs SET due_ts = MAX(due_ts, ?)", (now + FIRST_WAIT,))
        db.execute("UPDATE jobs SET started_ts = NULL WHERE ended_ts IS NULL OR started_ts > ended_ts")

    def due(self, now: int) -> Job | None:
        row = self.db.execute("SELECT name FROM jobs WHERE due_ts <= ? ORDER BY due_ts, name", (now,)).fetchall()
        return next((self.jobs[r["name"]] for r in row if r["name"] in self.jobs), None)

    async def work(self, job: Job, clock: Callable[[], int]) -> bool:
        """A failure is written down and tried again later: after 10 minutes, then 20, 40 and so on."""
        if self.running:
            raise ValueError("Another job is running. Wait for it to finish.")
        self.running = job.name
        self.db.execute("UPDATE jobs SET started_ts = ? WHERE name = ?", (clock(), job.name))
        try:
            note = await job.run(clock())
        except Exception as error:
            now = clock()
            log.warning("job %s: %s: %s", job.name, type(error).__name__, error)
            fails = self.db.execute("SELECT fails FROM jobs WHERE name = ?", (job.name,)).fetchone()[0] + 1
            wait = min(10 * MINUTE * 2 ** (fails - 1), LONGEST_WAIT)
            text = str(error) if isinstance(error, ValueError) else f"It did not finish ({type(error).__name__})."
            self.db.execute(
                "UPDATE jobs SET ended_ts=?, due_ts=?, note=?, fails=? WHERE name=?", (now, now + wait, text, fails, job.name)
            )
            return False
        finally:
            self.running = ""
        now = clock()
        self.db.execute(
            "UPDATE jobs SET ended_ts=?, good_ts=?, due_ts=?, note=?, fails=0 WHERE name=?",
            (now, now, now + job.every_ms, note, job.name),
        )
        return True

    def listed(self) -> list[dict[str, Any]]:
        rows = {r["name"]: dict(r) for r in self.db.execute("SELECT * FROM jobs")}
        return [
            {**rows[j.name], "title": j.title, "what": j.what, "every_ms": j.every_ms, "running": self.running == j.name}
            for j in self.jobs.values()
        ]
