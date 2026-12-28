"""Time helpers. All storage is UTC milliseconds."""

from __future__ import annotations

import time
from datetime import UTC, datetime
from zoneinfo import ZoneInfo

NEW_YORK = ZoneInfo("America/New_York")


def now_ms() -> int:
    return int(time.time() * 1000)


def utc_day(ts: int) -> str:
    return datetime.fromtimestamp(ts / 1000, UTC).strftime("%Y-%m-%d")


def day_start(ts: int) -> int:
    return ts - ts % 86_400_000


def gold_market_open(ts: int) -> bool:
    """Spot gold trades from Sunday 18:00 to Friday 17:00 New York time, with a break 17:00-18:00 each day."""
    t = datetime.fromtimestamp(ts / 1000, NEW_YORK)
    weekday, hour = t.weekday(), t.hour
    if weekday == 5:
        return False
    if weekday == 6:
        return hour >= 18
    if weekday == 4 and hour >= 17:
        return False
    return hour != 17


def sessions(ts: int) -> list[str]:
    """Main trading centres open now, using their own local clocks so daylight saving is right."""
    centres = (
        ("Tokyo", "Asia/Tokyo", 9, 18),
        ("London", "Europe/London", 8, 17),
        ("New York", "America/New_York", 8, 17),
    )
    out = []
    for name, zone, start, end in centres:
        t = datetime.fromtimestamp(ts / 1000, ZoneInfo(zone))
        if t.weekday() < 5 and start <= t.hour < end:
            out.append(name)
    return out
