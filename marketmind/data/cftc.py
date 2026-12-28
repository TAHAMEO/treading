"""Weekly large-trader positions in COMEX gold futures, from the US regulator's free public data."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

import httpx

URL = "https://publicreporting.cftc.gov/resource/72hh-3qpy.json"
GOLD = "088691"
RELEASE_DELAY_MS = 3 * 86_400_000 + 20 * 3_600_000 + 1_800_000


@dataclass(frozen=True, slots=True)
class CotWeek:
    ts: int
    known_ts: int
    open_interest: int
    funds_long: int
    funds_short: int

    @property
    def funds_net(self) -> int:
        return self.funds_long - self.funds_short


def parse(rows: list[dict[str, Any]]) -> list[CotWeek]:
    weeks = []
    for r in rows:
        day = datetime.fromisoformat(r["report_date_as_yyyy_mm_dd"][:10]).replace(tzinfo=UTC)
        ts = int(day.timestamp() * 1000)
        weeks.append(
            CotWeek(
                ts, ts + RELEASE_DELAY_MS, int(r["open_interest_all"]),
                int(r["m_money_positions_long_all"]), int(r["m_money_positions_short_all"]),
            )
        )  # fmt: skip
    return sorted(weeks, key=lambda w: w.ts)


async def fetch(client: httpx.AsyncClient) -> list[CotWeek]:
    params: dict[str, str | int] = {
        "cftc_contract_market_code": GOLD,
        "$order": "report_date_as_yyyy_mm_dd DESC",
        "$limit": 160,
    }
    response = await client.get(URL, params=params, timeout=30, follow_redirects=True)
    response.raise_for_status()
    return parse(response.json())


def net_rank(weeks: list[CotWeek]) -> float | None:
    """Where the newest net position sits within three years: 0 lowest, 1 highest."""
    if len(weeks) < 52:
        return None
    last = weeks[-156:]
    return sum(w.funds_net <= last[-1].funds_net for w in last) / len(last)
