"""Reads the trade history that the owner exports from MT5, Exness, Binance or MarketMind, and says what it shows.

Nothing is guessed: a row without a closing time or a result is left out and counted.
"""

from __future__ import annotations

import csv
import hashlib
import html
import io
import re
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import UTC, datetime
from itertools import pairwise
from typing import Any

import numpy as np

BIGGEST_ROWS = 50_000
MIN_TRADES = 30
"""Below this many trades a win rate says almost nothing."""
NAMES = {
    "opened": ("opening_time_utc", "opening_time", "open_time", "opened", "opened_utc", "open_date", "time"),
    "closed": ("closing_time_utc", "closing_time", "close_time", "closed", "closed_utc", "close_date", "time_2",
               "date_utc",
               "date"),
    "symbol": ("symbol", "instrument", "market", "pair"),
    "side": ("type", "side", "direction", "position_side"),
    "size": ("lots", "volume", "size", "quantity", "closed_vol", "amount"),
    "entry": ("opening_price", "open_price", "entry", "entry_price", "price"),
    "exit": ("closing_price", "close_price", "exit", "avg_close_price", "price_2"),
    "stop": ("stop_loss", "s_l", "sl", "stop"),
    "fee": ("commission_usd", "commission", "fee", "costs"),
    "swap": ("swap_usd", "swap", "funding"),
    "profit": ("profit_usd", "net_profit", "realized_profit", "realized_pnl", "closing_pnl", "profit",
               "result_usd", "net", "pnl"),
}  # fmt: skip
TIMES = ("%Y-%m-%d %H:%M:%S", "%Y.%m.%d %H:%M:%S", "%Y-%m-%d %H:%M", "%Y.%m.%d %H:%M", "%Y/%m/%d %H:%M:%S", "%Y/%m/%d %H:%M")
# These columns already hold what is left after costs.
AFTER_COSTS = {"net_profit", "net", "result_usd", "closing_pnl"}


@dataclass(frozen=True, slots=True)
class OwnTrade:
    opened: int | None
    closed: int
    symbol: str
    side: str
    size: float | None
    entry: float | None
    exit: float | None
    stop: float | None
    net: float

    @property
    def id(self) -> str:
        """The same for a trade read from a file and from MT5, which write prices and sizes a little differently."""
        what = (self.opened and self.opened // 1000, self.closed // 1000, self.symbol, self.side, f"{self.net:.2f}")
        return hashlib.sha256(repr(what).encode()).hexdigest()[:24]


def _key(x: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", x.lower()).strip("_")


def _number(x: str | None) -> float | None:
    """1 234.50, 1,234.50, -12.3 and "0.5 USDT" are numbers. Anything else is unknown."""
    text = re.sub(r"[\s\u00a0\u202f$]|[A-Za-z]{3,5}$", "", (x or "").strip()).replace("\u2212", "-")
    if re.fullmatch(r"-?\d+,\d{1,2}", text):
        text = text.replace(",", ".")
    try:
        value = float(text.replace(",", ""))
    except ValueError:
        return None
    return value if np.isfinite(value) else None


def _time(x: str | None) -> int | None:
    text = (x or "").strip().replace("T", " ").removesuffix("Z").removesuffix(" UTC")
    text = re.sub(r"\.\d{3,6}$|\+00:00$", "", text)
    for form in TIMES:
        try:
            return int(datetime.strptime(text, form).replace(tzinfo=UTC).timestamp() * 1000)
        except ValueError:
            continue
    return None


def _decode(body: bytes) -> str:
    """MT5 saves its report as UTF-16. Everybody else uses UTF-8."""
    if body[:2] in (b"\xff\xfe", b"\xfe\xff"):
        return body.decode("utf-16", "replace")
    return body.decode("utf-8-sig", "replace")


def _html_rows(text: str) -> Iterable[list[str]]:
    for row in re.findall(r"<tr[^>]*>(.*?)</tr>", text, re.IGNORECASE | re.DOTALL):
        # Hidden cells only carry the same facts in another form.
        cells = re.findall(r"<t[dh](?![^>]*class=\"hidden\")[^>]*>(.*?)</t[dh]>", row, re.IGNORECASE | re.DOTALL)
        yield [html.unescape(re.sub(r"<[^>]+>", "", c)).strip() for c in cells]


def _csv_rows(text: str) -> Iterable[list[str]]:
    head = text[:4000]
    mark = max(",;\t", key=head.count)
    yield from csv.reader(io.StringIO(text), delimiter=mark)


def _columns(row: list[str]) -> dict[str, int] | None:
    seen: dict[str, int] = {}
    for i, name in enumerate(map(_key, row)):
        # A report names two columns "Time" and two "Price": the second of each is the close.
        seen.setdefault(name if name not in seen else f"{name}_2", i)
    found = {ours: next((seen[n] for n in names if n in seen), -1) for ours, names in NAMES.items()}
    if found["profit"] < 0 or found["closed"] < 0 or found["symbol"] < 0:
        return None
    if found["closed"] == found["opened"]:
        found["opened"] = -1
    if found["exit"] < 0 and found["opened"] < 0:
        # A list of fills has one price, and for the closing ones it is the exit.
        found["entry"], found["exit"] = -1, found["entry"]
    found["after_costs"] = int(any(n in AFTER_COSTS for n, i in seen.items() if i == found["profit"]))
    return found


def parse(body: bytes) -> tuple[list[OwnTrade], int]:
    """The trades in a file, and how many rows had to be left out."""
    text = _decode(body)
    rows = _html_rows(text) if re.search(r"<t[rd]\b", text[:200_000], re.IGNORECASE) else _csv_rows(text)
    columns: dict[str, int] | None = None
    width, left_out = 0, 0
    out: dict[str, OwnTrade] = {}
    for count, row in enumerate(rows):
        if count > BIGGEST_ROWS:
            raise ValueError("This file is too long. Export a shorter period.")
        fresh = _columns(row)
        if fresh:
            columns, width = fresh, len(row)
            continue
        if columns is None or not any(row):
            continue
        if len(row) < width:
            # The next part of a report (orders, deals, a summary) has another shape.
            columns = None if len(row) <= 2 else columns
            continue
        cell = {k: row[i] if 0 <= i < len(row) else None for k, i in columns.items() if k != "after_costs"}
        closed, profit = _time(cell["closed"]), _number(cell["profit"])
        side = _key(cell["side"] or "")
        if closed is None or profit is None or not (cell["symbol"] or "").strip():
            left_out += 1
            continue
        if columns["opened"] < 0 and profit == 0:
            # In a list of fills the opening ones carry no result.
            continue
        if not columns["after_costs"]:
            # MT5 writes costs as negative numbers, Binance as positive ones. Both make the result smaller.
            fee = abs(_number(cell["fee"]) or 0.0)
            profit += (_number(cell["swap"]) or 0.0) - fee
        long = side in ("buy", "long") if columns["opened"] >= 0 else side in ("sell", "long")
        known = side in ("buy", "sell", "long", "short")
        t = OwnTrade(
            _time(cell["opened"]), closed, (cell["symbol"] or "").strip().upper()[:30],
            ("long" if long else "short") if known else "", _number(cell["size"]), _number(cell["entry"]),
            _number(cell["exit"]), _number(cell["stop"]) or None, round(profit, 8),
        )  # fmt: skip
        out[t.id] = t
    if not out:
        raise ValueError(
            "No finished trades were found in this file. Export the closed trades from MT5 (History, Report, HTML), "
            "from Exness or Binance (CSV), or from MarketMind."
        )
    return sorted(out.values(), key=lambda t: t.closed), left_out


def _part(rows: list[OwnTrade]) -> dict[str, Any]:
    net = np.array([t.net for t in rows])
    wins, losses = net[net > 0], net[net <= 0]
    return {
        "trades": len(net), "wins": len(wins), "total": float(net.sum()),
        "win_rate": len(wins) / len(net) if len(net) else None,
        "average": float(net.mean()) if len(net) else None,
        "average_win": float(wins.mean()) if len(wins) else None,
        "average_loss": float(losses.mean()) if len(losses) else None,
    }  # fmt: skip


def _groups(rows: list[OwnTrade], key: Any) -> list[dict[str, Any]]:
    found: dict[str, list[OwnTrade]] = {}
    for t in rows:
        found.setdefault(key(t), []).append(t)
    return [{"name": k, **_part(v)} for k, v in found.items()]


def likely_share(wins: int, count: int) -> tuple[float, float]:
    """Wilson's range: where the true win rate lies in 95 of 100 cases."""
    if not count:
        return 0.0, 1.0
    p, z = wins / count, 1.96
    middle, half = p + z * z / (2 * count), z * np.sqrt(p * (1 - p) / count + z * z / (4 * count * count))
    return float((middle - half) / (1 + z * z / count)), float((middle + half) / (1 + z * z / count))


HOURS = ("00 to 06", "06 to 12", "12 to 18", "18 to 24")
DAYS = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")


def _when(t: OwnTrade) -> datetime:
    return datetime.fromtimestamp((t.opened or t.closed) / 1000, UTC)


def review(rows: list[OwnTrade]) -> dict[str, Any]:
    """Every number in plain sums, and lessons only where the trades really show them."""
    rows = sorted(rows, key=lambda t: t.closed)
    all_ = _part(rows)
    net = [t.net for t in rows]
    gained, lost = sum(x for x in net if x > 0), -sum(x for x in net if x <= 0)
    run = longest = 0
    total = best = fall = 0.0
    curve = []
    for t in rows:
        run = run + 1 if t.net <= 0 else 0
        longest = max(longest, run)
        total += t.net
        best = max(best, total)
        fall = max(fall, best - total)
        curve.append([t.closed, round(total, 2)])
    win, loss = all_["average_win"], all_["average_loss"]
    needed = -loss / (win - loss) if win and loss else None
    low, high = likely_share(all_["wins"], all_["trades"])
    after_loss = [b for a, b in pairwise(rows) if a.net <= 0 and b.opened and 0 <= b.opened - a.closed <= 15 * 60_000]
    held = [(t.net > 0, (t.closed - t.opened) / 60_000) for t in rows if t.opened]
    hold = {
        name: float(np.median([m for w, m in held if w == won])) if any(w == won for w, _ in held) else None
        for name, won in (("win_minutes", True), ("loss_minutes", False))
    }
    out = {
        **all_, "from": rows[0].closed if rows else None, "to": rows[-1].closed if rows else None,
        "profit_factor": gained / lost if lost else None, "win_rate_low": low, "win_rate_high": high,
        "needed_win_rate": needed,
        "losing_run": longest, "biggest_fall": fall, "best": max(net, default=None), "worst": min(net, default=None),
        "without_stop": sum(t.stop is None for t in rows) if any(t.stop for t in rows) else None,
        "soon_after_loss": _part(after_loss), **hold,
        "symbols": sorted(_groups(rows, lambda t: t.symbol), key=lambda g: -g["trades"])[:12],
        "sides": _groups([t for t in rows if t.side], lambda t: t.side),
        "hours": sorted(_groups(rows, lambda t: HOURS[_when(t).hour // 6]), key=lambda g: g["name"]),
        "days": sorted(_groups(rows, lambda t: DAYS[_when(t).weekday()]), key=lambda g: DAYS.index(g["name"])),
        "curve": curve[:: max(1, len(curve) // 400)] + ([curve[-1]] if len(curve) > 400 else []),
    }  # fmt: skip
    return {**out, "lessons": lessons(out)}


def lessons(r: dict[str, Any]) -> list[dict[str, str]]:
    out = []

    def say(kind: str, text: str) -> None:
        out.append({"kind": kind, "text": text})

    n = r["trades"]
    if n < MIN_TRADES:
        say("note", f"Only {n} trades. Below {MIN_TRADES} luck decides more than skill, so read all of this with care.")
    if r["needed_win_rate"] is not None:
        have, need = r["win_rate"], r["needed_win_rate"]
        text = f"You win {have:.0%} of your trades. With wins and losses of your size you need {need:.0%} just to break even."
        say("good" if have > need else "bad", text)
        if have >= 0.6 and have <= need:
            say("bad", "You win often and still lose money, because one loss takes back several wins. Close losses sooner.")
    if r["win_minutes"] and r["loss_minutes"] and n >= MIN_TRADES and r["loss_minutes"] > 1.5 * r["win_minutes"]:
        times = r["loss_minutes"] / r["win_minutes"]
        say(
            "bad",
            f"You hold losing trades {times:.1f} times as long as winning ones. Set the stop before you enter and keep it.",
        )
    soon = r["soon_after_loss"]
    if soon["trades"] >= 10 and soon["average"] < min(0.0, r["average"]):
        say(
            "bad",
            f"{soon['trades']} trades opened within 15 minutes after a loss lost {-soon['total']:.2f}. Take a break.",
        )
    if r["without_stop"] and n >= MIN_TRADES and r["without_stop"] / n > 0.2:
        say("bad", f"{r['without_stop']} of {n} trades had no stop. One of them can cost more than all your wins.")
    for name in ("symbols", "hours", "days", "sides"):
        for g in r[name]:
            if g["trades"] >= MIN_TRADES and g["total"] < 0 < r["total"] - g["total"]:
                what = f"{g['name'].capitalize() if name == 'sides' else g['name']}: {g['trades']} trades, {g['total']:+.2f}."
                say("note", f"{what} Everything else together made money.")
    if r["best"] and r["total"] > 0 and r["best"] > 0.5 * r["total"] and n > 10:
        say("note", "More than half of your profit came from one trade. Without it the picture is much weaker.")
    return out[:8]
