"""Fetches the week's economic calendar, the newest headlines and the crypto mood index. All are free and need no key."""

from __future__ import annotations

import json
import re
from collections import Counter
from dataclasses import asdict, dataclass, field
from datetime import datetime
from email.utils import parsedate_to_datetime
from functools import cache
from pathlib import Path
from typing import Any
from xml.etree import ElementTree  # nosec B405

import httpx

from marketmind.news import tone

CALENDAR = "https://nfs.faireconomy.media/ff_calendar_thisweek.json"
MOOD = "https://api.alternative.me/fng/?limit=30"
SEARCH = "https://news.google.com/rss/search?q=({})+({})+when:2d&hl=en-US&gl=US&ceid=US:en"
PAPERS = "+OR+".join(f"site:{x}" for x in (
    "reuters.com", "cnbc.com", "bloomberg.com", "marketwatch.com", "kitco.com", "fxstreet.com", "investing.com",
    "forexlive.com",
    "fxempire.com", "barrons.com", "finance.yahoo.com", "wsj.com", "ft.com", "forex.com", "coindesk.com", "theblock.co",
    "decrypt.co", "mining.com",
))  # fmt: skip
"""Newsrooms that report on markets. Without this list most of what comes back is shop price lists and betting pages."""
SOURCES = {
    tone.GOLD: (SEARCH.format("gold+OR+bullion", PAPERS),),
    tone.COIN: (SEARCH.format("bitcoin+OR+ethereum", PAPERS), "https://cointelegraph.com/rss"),
}
NO_NEWS = re.compile(
    r"rates? today|price today in|prediction & odds|price on \d|stock (?:price|quote)|interactive chart|"
    r"historical (?:data|prices)|exchange rate|converter|\bto usd\b",
    re.IGNORECASE,
)
HOUR, DAY = 3_600_000, 86_400_000
BIGGEST = 5_000_000
FRESH_MS = 6 * HOUR
"""A calendar older than this no longer counts as read."""
KEEP_MS = 36 * HOUR


@dataclass(frozen=True, slots=True)
class Event:
    ts: int
    name: str
    country: str
    impact: str
    forecast: str
    previous: str

    @property
    def stops_trades(self) -> bool:
        """Big US news moves gold and crypto, and the spread widens many times over for a moment."""
        return self.country == "USD" and self.impact == "High"


@dataclass(frozen=True, slots=True)
class Headline:
    ts: int
    title: str
    source: str
    link: str
    market: str


@dataclass(slots=True)
class News:
    """Everything the app has read so far."""

    events: list[Event] = field(default_factory=list)
    events_ts: int = 0
    headlines: dict[str, list[Headline]] = field(default_factory=dict)
    headlines_ts: int = 0
    mood: list[tuple[int, int, str]] = field(default_factory=list)
    errors: dict[str, str] = field(default_factory=dict)

    def covers(self, now: int) -> bool:
        """Whether the calendar was read not long ago and is about the days around `now`."""
        if not self.events or not 0 <= now - self.events_ts <= FRESH_MS:
            return False
        first = self.events[0].ts
        return -2 * DAY < now - first < 8 * DAY

    def big(self) -> list[tuple[int, str]]:
        return [(e.ts, e.name) for e in self.events if e.stops_trades]


@cache
def effects() -> dict[str, Any]:
    found: dict[str, Any] = json.loads(Path(__file__).with_name("effects.json").read_text(encoding="utf-8"))
    return found


async def _get(client: httpx.AsyncClient, url: str) -> bytes:
    r = await client.get(url, timeout=20, follow_redirects=True)
    r.raise_for_status()
    if len(r.content) > BIGGEST:
        raise ValueError("the answer is far too long")
    return r.content


def _text(x: Any, limit: int = 200) -> str:
    """One clean line. Whatever a website sends, no control characters and no endless text reach the screen."""
    return re.sub(r"\s+", " ", re.sub(r"[\x00-\x1f\x7f-\x9f\u200b-\u200f\u202a-\u202e\u2066-\u2069]", " ", str(x))).strip()[
        :limit
    ]


def parse_calendar(body: bytes) -> list[Event]:
    rows = json.loads(body)
    if not isinstance(rows, list) or not rows:
        raise ValueError("the calendar is empty")
    out = []
    for r in rows:
        when = datetime.fromisoformat(r["date"])
        if when.tzinfo is None:
            raise ValueError("the calendar has a time without a time zone")
        more = (_text(r.get(k) or "", 30) for k in ("country", "impact", "forecast", "previous"))
        out.append(Event(int(when.timestamp() * 1000), _text(r["title"], 100), *more))
    return sorted(out, key=lambda e: e.ts)


def parse_rss(body: bytes, market: str) -> list[Headline]:
    # Files that define their own entities can blow up to gigabytes, and no news feed needs them.
    if re.search(rb"<!(DOCTYPE|ENTITY)", body, re.IGNORECASE):
        raise ValueError("the feed is not a plain one")
    out = []
    for item in ElementTree.fromstring(body).iter("item"):  # nosec B314  # noqa: S314
        title, link, date = (item.findtext(k) or "" for k in ("title", "link", "pubDate"))
        source = _text(item.findtext("source") or "Cointelegraph", 60)
        title = _text(title, 240).removesuffix(f" - {source}")
        if not title or not link.startswith("https://"):
            continue
        try:
            ts = int(parsedate_to_datetime(date).timestamp() * 1000)
        except (TypeError, ValueError):
            continue
        out.append(Headline(ts, title, source, link[:2000], market))
    return out


def parse_mood(body: bytes) -> list[tuple[int, int, str]]:
    rows = [
        (int(r["timestamp"]) * 1000, int(r["value"]), _text(r["value_classification"], 30)) for r in json.loads(body)["data"]
    ]
    if not all(0 <= value <= 100 for _, value, _ in rows):
        raise ValueError("the mood index is out of range")
    return sorted(rows)


async def read_calendar(client: httpx.AsyncClient, news: News, now: int) -> None:
    news.events = parse_calendar(await _get(client, CALENDAR))
    news.events_ts = now


async def read_mood(client: httpx.AsyncClient, news: News) -> None:
    news.mood = parse_mood(await _get(client, MOOD))


async def read_headlines(client: httpx.AsyncClient, news: News, now: int) -> None:
    """New ones are added to what was read before. The same story from several papers is kept once."""
    worked, error = False, None
    for market, urls in SOURCES.items():
        found: list[Headline] = []
        for url in urls:
            try:
                found += parse_rss(await _get(client, url), market)
                worked = True
            except (httpx.HTTPError, ValueError, ElementTree.ParseError) as e:
                error = e
        known: dict[str, Headline] = {}
        for h in sorted([*news.headlines.get(market, []), *found], key=lambda h: h.ts):
            if now - KEEP_MS < h.ts <= now + HOUR and market in tone.read(h.title).about and not NO_NEWS.search(h.title):
                known.setdefault(" ".join(re.findall(r"[a-z0-9]+", h.title.lower())[:8]), h)
        news.headlines[market] = sorted(known.values(), key=lambda h: -h.ts)[:80]
    if not worked and error:
        raise error
    news.headlines_ts = now


def told(h: Headline) -> dict[str, Any]:
    r = tone.read(h.title)
    why = [{"text": text, "side": side} for text, side in r.reasons[h.market]]
    return {**asdict(h), "said": r.said[h.market], "tone": r.tone(h.market), "guess": r.guess, "reasons": why}


def summary(rows: list[dict[str, Any]], now: int) -> dict[str, Any]:
    """What the headlines of the last day say, counted. Guesses about the future are left out."""
    day = [r for r in rows if now - r["ts"] <= DAY and not r["guess"]]
    up, down = sum(r["tone"] > 0 for r in day), sum(r["tone"] < 0 for r in day)
    count: Counter[tuple[str, int]] = Counter((w["text"], w["side"]) for r in day for w in r["reasons"])
    clear = up + down
    share = up / clear if clear else None
    word = "UNKNOWN" if share is None or clear < 5 else "UP" if share >= 0.65 else "DOWN" if share <= 0.35 else "MIXED"
    return {
        "headlines": len(day), "up": up, "down": down, "silent": len(day) - clear, "share_up": share, "word": word,
        "reasons": [{"text": t, "side": s, "count": n} for (t, s), n in count.most_common(5)],
    }  # fmt: skip
