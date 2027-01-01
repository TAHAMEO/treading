"""Reports for a day, a week, a month, a quarter or any other time: on screen, as a page, as a PDF and as a table."""

from __future__ import annotations

import csv
import html
import io
import sqlite3
from collections.abc import Sequence
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any
from zoneinfo import ZoneInfo

from marketmind import __version__
from marketmind.api.views import page
from marketmind.core.clock import now_ms, sessions
from marketmind.core.instruments import INSTRUMENTS
from marketmind.core.pdf import Pdf
from marketmind.engine import forecasts, registry, shadow
from marketmind.engine.app import Engine
from marketmind.ledger.ledger import Kind, LedgerName
from marketmind.research import percent, three_way
from marketmind.strategy.signals import STRATEGIES

PAKISTAN = ZoneInfo("Asia/Karachi")
SOURCE = {
    "PAPER": "Paper trades on live prices (simulated)", "PRACTICE": "Practice trades on made-up prices (simulated)",
    "CHALLENGE": "The small challenge account on live prices (simulated)", "OWN": "Your own trades, from files you imported",
}  # fmt: skip
TURNOVER = "Costs are in US dollars: fees, slippage and holding costs, each counted once. The spread is inside the prices."


def span(kind: str, now: int, start: int = 0, end: int = 0) -> tuple[int, int]:
    """Whole days, weeks, months and quarters as the calendar in Pakistan has them, up to now."""
    t = datetime.fromtimestamp(now / 1000, PAKISTAN).replace(hour=0, minute=0, second=0, microsecond=0)
    if kind == "custom":
        if not 0 <= start < end:
            raise ValueError("The first day must come before the last day.")
        return start, end
    if kind == "week":
        t -= timedelta(days=t.weekday())
    elif kind == "month":
        t = t.replace(day=1)
    elif kind == "quarter":
        t = t.replace(day=1, month=(t.month - 1) // 3 * 3 + 1)
    elif kind == "all":
        return 0, now
    return int(t.timestamp() * 1000), now


def _session(ts: int) -> str:
    return " + ".join(sessions(ts)) or "Quiet hours"


def _trades(e: Engine, ledger: str, start: int, end: int) -> list[percent.Done]:
    if ledger == "OWN":
        return [
            percent.Done(t.net, 0.0, 0.0, at, t.closed, t.symbol, "Your own", _session(at), "")
            for t in e.own_trades() if start <= t.closed < end
            for at in [t.opened or t.closed]
        ]  # fmt: skip
    rows = e.db.execute(
        "SELECT * FROM trades WHERE ledger=? AND status='CLOSED' AND closed_ts>=? AND closed_ts<? ORDER BY closed_ts, id",
        (ledger, start, end),
    )
    return [
        percent.Done(
            float(Decimal(r["gross"]) - Decimal(r["costs"])), float(Decimal(r["risk"])), float(Decimal(r["costs"])),
            r["opened_ts"], r["closed_ts"], e.states[r["symbol"]].inst.name,
            STRATEGIES[r["strategy"]].name if r["strategy"] in STRATEGIES else "Your own idea",
            _session(r["opened_ts"]), r["exit_reason"],
        )
        for r in rows
    ]  # fmt: skip


def _account(e: Engine, ledger: str, start: int, end: int) -> dict[str, Any]:
    """Money in and out is kept apart from results, so a deposit never looks like a win."""
    if ledger == "OWN":
        return {"start": None, "end": None, "growth": None, "fall": None, "flows": None, "curve": []}
    entries = e.ledger.entries(LedgerName(ledger))
    roots = {t.id: t for t in entries}
    begin = float(sum((t.amount for t in entries if t.ts < start), Decimal(0)))
    steps, curve = list[tuple[str, float]](), list[list[float]]()
    value, flows = begin, 0.0
    shown = begin
    for t in (t for t in entries if start <= t.ts < end):
        root = t
        while root.reverses is not None:
            root = roots[root.reverses]
        flow = root.kind in (Kind.DEPOSIT, Kind.WITHDRAWAL)
        amount = float(t.amount)
        steps.append(("flow" if flow else "result", amount))
        if flow:
            flows += amount
            # The first deposit is where the curve starts. Later money in and out does not move it.
            shown = shown if shown > 0 else value + amount
        else:
            # In percent of what was there, so a loss on a doubled account is not drawn twice as deep.
            shown = shown * (value + amount) / value if value > 0 else shown + amount
        value += amount
        curve.append([t.ts, round(shown, 2)])
    return {
        "start": begin, "end": value, "growth": percent.growth(steps, begin),
        "fall": percent.largest_fall([c[1] for c in curve]),
        "flows": flows, "curve": curve[-2000:],
    }  # fmt: skip


def forecast_lines(db: sqlite3.Connection, start: int, end: int) -> list[dict[str, Any]]:
    """The champion's record for each market and horizon. What is not over yet is counted, never scored."""
    model = registry.one(db, registry.CHAMPION) or three_way.TABLE
    rows = forecasts.read(db, "model = ? AND made_ts >= ? AND made_ts < ?", (model, start, end))
    out = []
    for symbol, hours in sorted({(r["symbol"], r["hours"]) for r in rows}):
        mine = [r for r in rows if (r["symbol"], r["hours"]) == (symbol, hours)]
        market = three_way.market_of(symbol)
        found = forecasts.marks(mine, three_way.model()["horizons"][str(hours)]["tested"][market]["shares"])
        count = {s: sum(r["state"] == s for r in mine) for s in ("WAITING", "NO_PRICE", "DECLINED")}
        out.append({"symbol": symbol, "name": INSTRUMENTS[symbol].name, "hours": hours, "model": model, **found, **count})
    return out


async def made(e: Engine, ledger: str, kind: str, start: int = 0, end: int = 0) -> dict[str, Any]:
    """The same report. Its sums over the forecast record are done beside the screen."""
    first, last = span(kind, now_ms(), start, end)
    hour = last if kind == "custom" else last // 3_600_000
    lines = await e.duties.read(("report", first, hour), lambda db: forecast_lines(db, first, last))
    return build(e, ledger, kind, start, end, lines)


def build(
    e: Engine, ledger: str, kind: str, start: int = 0, end: int = 0, lines: list[dict[str, Any]] | None = None
) -> dict[str, Any]:
    now = now_ms()
    first, last = span(kind, now, start, end)
    trades = _trades(e, ledger, first, last)
    whole = percent.summary(trades)
    lines = forecast_lines(e.db, first, last) if lines is None else lines
    seen = e.db.execute("SELECT COUNT(*), SUM(blocker != '') FROM signals WHERE ts>=? AND ts<?", (first, last)).fetchone()
    missing = []
    if not trades:
        missing.append("No trade was closed in this time, so there is no win rate.")
    elif whole["few"]:
        missing.append(f"Only {len(trades)} trades. Below {percent.FEW} trades a win rate says almost nothing.")
    if ledger == "OWN":
        missing.append("Imported trades have no planned risk, so there is no result in R and no costs of their own.")
    if not any(x["enough"] for x in lines):
        missing.append("Too few finished forecasts for a share that means something.")
    report = {
        "run": f"{ledger.lower()}-{kind}-{first}-{now}", "made_ts": now, "version": __version__, "ledger": ledger,
        "source": SOURCE[ledger], "kind": kind, "from": first, "to": last, "currency": "USD", "zone": "Asia/Karachi (UTC+5)",
        "costs_note": TURNOVER, "whole": whole, "account": _account(e, ledger, first, last),
        "ideas": percent.parts(trades, lambda t: t.idea), "markets": percent.parts(trades, lambda t: t.market),
        "sessions": percent.parts(trades, lambda t: t.session), "reasons": percent.parts(trades, lambda t: t.reason or "-"),
        "forecasts": lines, "signals": {"seen": seen[0], "blocked": seen[1] or 0}, "skipped": shadow.skipped(e.db),
        "missing": missing, "to_do": _to_do(whole, trades),
    }  # fmt: skip
    return page({**report, "urdu": urdu(report)})


def _to_do(whole: dict[str, Any], trades: Sequence[percent.Done]) -> list[str]:
    """Up to three things that the numbers themselves show. Small samples are named as such."""
    out = []
    gross = whole["net"] + whole["costs"]
    if trades and whole["costs"] > 0 and gross > 0 and whole["costs"] > 0.3 * gross:
        out.append(
            f"Costs took {100 * whole['costs'] / gross:.0f}% of what the trades made before costs. "
            "Fewer, wider trades pay less."
        )
    if whole["average_win"] and whole["average_loss"] and -whole["average_loss"] > 1.5 * whole["average_win"]:
        out.append("The average loss is much bigger than the average win. Look at trades that ran past their plan.")
    worst = percent.parts(trades, lambda t: t.market)[-1:] if trades else []
    if worst and worst[0]["net"] < 0:
        few = " (few trades)" if worst[0]["few"] else ""
        out.append(f"{worst[0]['name']} cost the most: {worst[0]['net']:+.2f} USD in {worst[0]['trades']} trades{few}.")
    by_hand = [t for t in trades if t.reason == "MANUAL"]
    if by_hand and sum(t.net for t in by_hand) < 0:
        out.append(f"{len(by_hand)} trades closed by hand lost {-sum(t.net for t in by_hand):.2f} USD together.")
    return out[:3]


def urdu(r: dict[str, Any]) -> list[str]:
    """One page in Urdu with Latin letters."""
    w, a = r["whole"], r["account"]
    day = f"{_day(r['from'])} se {_day(r['to'])} tak" if r["from"] else f"Shuru se {_day(r['to'])} tak"
    whose = "Yeh aap ki apni trades hain." if r["ledger"] == "OWN" else "Yeh kaghazi paise hain, asli nahi."
    out = [f"Yeh report {day} ki hai.", whose]
    if not w["trades"]:
        return [*out, "Is waqt mein koi trade band nahi hui, is liye jeet ki sharah nahi bata sakte."]
    out.append(f"{w['trades']} trades band huin: {w['won']} jeetin, {w['lost']} haarin, {w['even']} barabar.")
    out.append(f"Jeet ki sharah {w['win_rate']:.0f}% rahi.")
    out.append(f"Kul nateeja {w['net']:+.2f} dollar. Kharcha {w['costs']:.2f} dollar tha, jo is mein se nikal chuka hai.")
    if w["expectancy"] is not None:
        out.append(f"Har trade ka ausat {w['expectancy']:+.2f} R. 1 R woh raqam hai jo ek trade mein khatre par lagti hai.")
    if a["fall"] is not None:
        out.append(f"Sab se bari girawat {a['fall']:.1f}% thi.")
    if w["few"]:
        out.append(
            f"Yaad rahe: {w['trades']} trades bohot kam hain. 30 se kam trades par jeet ki sharah bharose ke qabil nahi."
        )
    out.append("Purana nateeja agli trade ka waada nahi hai.")
    return out


def _day(ts: int) -> str:
    return datetime.fromtimestamp(ts / 1000, PAKISTAN).strftime("%d %b %Y")


def _num(x: Any, form: str = ".2f", unit: str = "") -> str:
    """Not worked out is a dash, and never a zero."""
    return "-" if x is None else f"{float(x):{form}}{unit}"


def _facts(r: dict[str, Any]) -> list[tuple[str, str]]:
    w, a = r["whole"], r["account"]
    won = f"{_num(w['win_rate'], '.1f', '%')} ({w['won']} of {w['trades']})" if w["trades"] else "-"
    likely = f" (likely {_num(w['low'], '+.2f')} to {_num(w['high'], '+.2f')})" if w["low"] is not None else ""
    return [
        ("Closed trades", str(w["trades"])), ("Win rate", won), ("Loss rate", _num(w["loss_rate"], ".1f", "%")),
        ("Ended at zero", _num(w["even_rate"], ".1f", "%")), ("Result after costs", _num(w["net"], "+.2f", " USD")),
        ("Costs", _num(w["costs"], ".2f", " USD")), ("Average result", _num(w["expectancy"], "+.2f", " R") + likely),
        ("Profit factor", _num(w["profit_factor"]) if w["lost"] else "- (no loss)" if w["trades"] else "-"),
        ("Growth without deposits", _num(a["growth"], "+.2f", "%")), ("Largest fall", _num(a["fall"], ".2f", "%")),
        ("Longest losing run", str(w["losing_run"])),
        ("Signals seen and blocked", f"{r['signals']['seen']} and {r['signals']['blocked']}"),
    ]  # fmt: skip


HEAD = ("", "Trades", "Win rate", "Average", "Result")


def _part_rows(rows: Sequence[dict[str, Any]]) -> list[tuple[str, ...]]:
    return [
        (x["name"], str(x["trades"]), _num(x["win_rate"], ".0f", "%"), _num(x["expectancy"], "+.2f", " R"),
         _num(x["net"], "+.2f", " USD"))
        for x in rows
    ]  # fmt: skip


FORECAST_HEAD = ("Forecast", "Done", "Right", "Usual answer", "In the 80% range", "Waiting", "Declined")


def _forecast_rows(rows: Sequence[dict[str, Any]]) -> list[tuple[str, ...]]:
    def share(x: dict[str, Any], key: str) -> str:
        return _num(100 * x[key], ".0f", "%") if x["enough"] else "too few" if x["done"] else "-"

    return [
        (f"{x['name']}, {x['hours']} h", f"{x['done']} ({x['separate']} apart)", share(x, "right"), share(x, "usual_right"),
         share(x, "inside"), str(x["WAITING"]), str(x["DECLINED"]))
        for x in rows
    ]  # fmt: skip


GROUPS = (("Ideas", "ideas"), ("Markets", "markets"), ("Trading hours", "sessions"), ("How trades ended", "reasons"))


def _title(r: dict[str, Any]) -> str:
    first = _day(r["from"]) if r["from"] else "the start"
    return f"{first} to {_day(r['to'])}"


def _foot(r: dict[str, Any]) -> str:
    made = datetime.fromtimestamp(r["made_ts"] / 1000, PAKISTAN).strftime("%d %b %Y %H:%M")
    return f"Made {made}, {r['zone']}. MarketMind {r['version']}. Report {r['run']}. {r['costs_note']}"


def as_pdf(r: dict[str, Any]) -> bytes:
    p = Pdf(f"MarketMind report, {_title(r)}")
    p.text("MarketMind report", 20, True, gap=2)
    p.text(f"{_title(r)}. {r['source']}.", 10.5, colour=(0.38, 0.4, 0.46), gap=10)
    p.table([("In numbers", ""), *_facts(r)], (0.5, 0.5))
    if len(r["account"]["curve"]) > 1:
        p.text("The account, results only", 12, True)
        p.line_chart([c[1] for c in r["account"]["curve"]], 110, (0.15, 0.39, 0.92))
    for title, key in GROUPS:
        if r[key]:
            p.text(title, 12, True)
            p.table([HEAD, *_part_rows(r[key])], (0.4, 0.12, 0.14, 0.16, 0.18))
    if r["forecasts"]:
        p.text("Forecasts", 12, True)
        p.table([FORECAST_HEAD, *_forecast_rows(r["forecasts"])], (0.29, 0.16, 0.1, 0.13, 0.14, 0.09, 0.09))
    for title, lines in (
        ("What to look at", r["to_do"]),
        ("What is missing", r["missing"]),
        ("Khulasa (Roman Urdu)", r["urdu"]),
    ):
        if lines:
            p.text(title, 12, True)
            for x in lines:
                p.text(f"- {x}", 9.5, gap=1)
            p.y -= 8
    p.text(_foot(r), 8, colour=(0.38, 0.4, 0.46))
    return p.done()


def as_csv(e: Engine, r: dict[str, Any]) -> str:
    out = io.StringIO()
    w = csv.writer(out)
    w.writerow(
        ["closed_utc", "opened_utc", "market", "idea", "net_usd", "costs_usd", "planned_risk_usd", "result_r", "ended_by"]
    )
    for t in _trades(e, r["ledger"], r["from"], r["to"]):
        when = [datetime.fromtimestamp(x / 1000, UTC).strftime("%Y-%m-%d %H:%M:%S") for x in (t.closed, t.opened)]
        market = "'" + t.market if t.market[:1] in "=+-@" else t.market
        known = (round(t.costs, 2), round(t.risk, 2), None if t.r is None else round(t.r, 4)) if t.risk else ("", "", "")
        w.writerow([*when, market, t.idea, round(t.net, 2), *known, t.reason])
    return out.getvalue()


STYLE = (
    "body{font:15px/1.55 system-ui,Segoe UI,sans-serif;color:#171a21;background:#fff;max-width:860px;margin:32px auto;"
    "padding:0 20px}"
    "h1{font-size:28px;margin:0}h2{font-size:18px;margin:30px 0 8px}p.soft,footer{color:#5b606c}"
    "footer{font-size:12px;margin-top:36px}"
    "table{border-collapse:collapse;width:100%}td,th{padding:7px 8px;border-bottom:1px solid #e3e5ea;text-align:right}"
    "td:first-child,th:first-child{text-align:left}th{color:#5b606c;font-weight:600;font-size:13px}.wrap{overflow-x:auto}"
    "svg{width:100%;height:auto}@media print{body{margin:0}}"
)


def _html_table(head: Sequence[str], rows: Sequence[Sequence[str]]) -> str:
    def line(cells: Sequence[str], tag: str) -> str:
        return "<tr>" + "".join(f"<{tag}>{html.escape(c)}</{tag}>" for c in cells) + "</tr>"

    return f'<div class="wrap"><table>{line(head, "th")}{"".join(line(r, "td") for r in rows)}</table></div>'


def _svg(curve: Sequence[Sequence[float]]) -> str:
    values = [c[1] for c in curve]
    low, high = min(values), max(values)
    size = (high - low) or 1.0
    points = " ".join(f"{800 * i / (len(values) - 1):.1f},{190 - 180 * (v - low) / size:.1f}" for i, v in enumerate(values))
    label = f"The account went from {values[0]:.2f} to {values[-1]:.2f} dollars"
    return (
        f'<svg viewBox="0 0 800 200" role="img" aria-label="{label}"><polyline points="{points}" fill="none" '
        f'stroke="#2563eb" stroke-width="2.5" stroke-linejoin="round"/></svg><p class="soft">{label}.</p>'
    )


def as_html(r: dict[str, Any]) -> str:
    """One page that needs nothing else, so it can be kept or sent."""
    body = [f"<h1>MarketMind report</h1><p class='soft'>{html.escape(_title(r))}. {html.escape(r['source'])}.</p>"]
    body.append(_html_table(("In numbers", ""), _facts(r)))
    if len(r["account"]["curve"]) > 1:
        body.append("<h2>The account, results only</h2>" + _svg(r["account"]["curve"]))
    body += [f"<h2>{title}</h2>" + _html_table(HEAD, _part_rows(r[key])) for title, key in GROUPS if r[key]]
    if r["forecasts"]:
        body.append("<h2>Forecasts</h2>" + _html_table(FORECAST_HEAD, _forecast_rows(r["forecasts"])))
    for title, lines in (
        ("What to look at", r["to_do"]),
        ("What is missing", r["missing"]),
        ("Khulasa (Roman Urdu)", r["urdu"]),
    ):
        if lines:
            body.append(f"<h2>{title}</h2><ul>" + "".join(f"<li>{html.escape(x)}</li>" for x in lines) + "</ul>")
    return (
        f'<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width">'
        f"<title>MarketMind report</title><style>{STYLE}</style><body>{''.join(body)}"
        f"<footer>{html.escape(_foot(r))}</footer></body></html>"
    )
