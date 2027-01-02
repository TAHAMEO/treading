"""What the Home, Forecasts, Challenge, Assistant and Health screens show, and what Claude reads about them."""

from __future__ import annotations

import asyncio
import sqlite3
from dataclasses import asdict
from decimal import Decimal
from typing import Any

from marketmind import __version__
from marketmind.api import reports, views
from marketmind.api.views import page
from marketmind.core.clock import now_ms
from marketmind.core.types import TIMEFRAMES, Side
from marketmind.data import local_ai
from marketmind.engine import assistant, backup, challenge, forecasts, plan, registry, shadow
from marketmind.engine.analysis import analyse
from marketmind.engine.app import Engine
from marketmind.engine.duties import duel
from marketmind.engine.today import today as what_now
from marketmind.ledger.ledger import LedgerName
from marketmind.research import three_way
from marketmind.risk.gate import SIZE_TEXT
from marketmind.risk.sizing import size_position

GOING = {
    "gap": (Decimal("1.5"), "Price jumps past the stop by half of its distance"),
    "jump": (Decimal(2), "Price jumps past the stop by its whole distance"),
}


def today(e: Engine) -> dict[str, Any]:
    now = now_ms()
    recent = e.db.execute("SELECT COUNT(*) FROM trades WHERE ledger='PAPER' AND opened_ts>?", (now - 86_400_000,)).fetchone()
    return page({**what_now(e, now), "opened_today": recent[0], "forecasts": _newest(e)})


def _newest(e: Engine) -> dict[str, list[dict[str, Any]]]:
    """The champion's forecasts that are still open, for every market."""
    model = registry.one(e.db, registry.CHAMPION)
    rows = forecasts.read(e.db, "model = ? AND state = 'WAITING' AND made_ts > ?", (model, now_ms() - 2 * 3_600_000))
    out: dict[str, list[dict[str, Any]]] = {}
    for r in rows:
        mine = out.setdefault(r["symbol"], [])
        if r["hours"] not in {x["hours"] for x in mine}:
            mine.append(r)
    return out


async def record(e: Engine, symbol: str) -> dict[str, Any]:
    """Every forecast ever made for a market: the newest, how the finished ones came out, and both models side by side."""
    horizons = await e.duties.read(("record", symbol), lambda db: _horizons(db, symbol))
    return page(
        {
            "symbol": symbol, "decimals": e.states[symbol].inst.decimals, "note": e.duties.forecast_note,
            "real": not e.states[symbol].inst.simulated, "horizons": horizons, "least": forecasts.LEAST,
        }
    )  # fmt: skip


def _horizons(db: sqlite3.Connection, symbol: str) -> list[dict[str, Any]]:
    horizons = []
    champion, challenger = registry.one(db, registry.CHAMPION), registry.one(db, registry.CHALLENGER)
    for hours in three_way.HOURS:
        tested = three_way.model()["horizons"][str(hours)]["tested"][three_way.market_of(symbol)]
        rows = forecasts.read(db, "symbol = ? AND hours = ?", (symbol, hours))
        sides = {}
        for role, model in (("champion", champion), ("challenger", challenger)):
            mine = [r for r in rows if r["model"] == model]
            counts = {s: sum(r["state"] == s for r in mine) for s in ("WAITING", "NO_PRICE", "DECLINED")}
            sides[role] = {"model": model, **forecasts.marks(mine, tested["shares"]), **counts}
        mine = [r for r in rows if r["model"] == champion]
        newest = next((r for r in mine if r["state"] == forecasts.WAITING), None)
        horizons.append({"hours": hours, "newest": newest, "tested": tested, **sides, "latest": [_row(r) for r in mine[:60]]})
    return horizons


def _row(r: dict[str, Any]) -> dict[str, Any]:
    done = r["state"] == forecasts.DONE
    keys = ("id", "made_ts", "until_ts", "state", "why", "price", "low", "high", "up", "flat", "down", "end")
    return {
        **{k: r[k] for k in keys}, "came": ("DOWN", "FLAT", "UP")[forecasts.outcome(r)] if done else None,
        "inside": r["low"] <= r["end"] <= r["high"] if done else None,
    }  # fmt: skip


async def models(e: Engine) -> dict[str, Any]:
    return page(
        {
            **registry.listed(e.db), "duel": await e.duties.read("duel", duel), "idea": shadow.compare(e.db, now_ms()),
            "skipped": shadow.skipped(e.db), "need_days": registry.NEED_DAYS, "need_moments": registry.NEED_MOMENTS,
            "skip_range": e.settings.skip_range, "costs": plan.cost_cases(),
        }
    )  # fmt: skip


def small_account(e: Engine) -> dict[str, Any]:
    now = now_ms()
    fits = []
    for symbol, state in e.states.items():
        if state.inst.simulated or state.inst.source != "okx" or state.quote is None:
            continue
        price = float(state.quote.mid)
        a = e.analysis(symbol, "4h")
        if a is not None:
            share = 2 * float(a.context.v.atr[-1]) / price
            fits.append({"name": state.inst.name, "risk": challenge.smallest(symbol, price, share)})
    return page(
        {
            "current": challenge.current(e.db), "past": challenge.past(e.db), "on": e.settings.challenge_on,
            "risk_pct": e.settings.challenge_risk_pct, "measured": challenge.measured(), "fits": fits,
            "left_out": e.challenge_refusal,
            "paper": views.paper(e, LedgerName.CHALLENGE), "now": now,
        }
    )  # fmt: skip


async def health(e: Engine) -> dict[str, Any]:
    local = await local_ai.models()
    look = await asyncio.to_thread(lambda: e.computer)
    return page(
        {
            "jobs": e.duties.keeper.listed(), "paused": e.settings.jobs_paused, "backup": backup.note(e.folder),
            "records": str(e.folder), "computer": look, "local": local, "advice": local_ai.advice(look["ram_gb"]),
            "chosen": e.settings.local_model, "claude_ts": e.claude_ts, "version": __version__,
            "reviews": [
                dict(r) for r in e.db.execute("SELECT ts, kind FROM reviews ORDER BY id DESC LIMIT 12")
            ],
        }
    )  # fmt: skip


async def ask(e: Engine, question: str) -> dict[str, Any]:
    language, model = e.settings.language, e.settings.local_model
    live: dict[int, dict[str, Any]] = {}
    if assistant.topic_of(question) == "forecast":
        live = await e.duties.read("all markets", assistant.live_marks)
    found = assistant.answer(e, question, language, live)
    out = {
        **asdict(found), "examples": assistant.EXAMPLES[language], "worded_by": "", "seconds": None, "note": "",
        "ts": now_ms(), "shared": "Nothing left this computer.",
    }  # fmt: skip
    if model and found.cards:
        facts = "\n".join([*found.lines, *(f"{c.title}: {'; '.join(c.facts)}" for c in found.cards)])
        try:
            text, seconds = await local_ai.word(model, question, facts, language)
        except local_ai.LocalAiError as error:
            return page({**out, "note": str(error)})
        if local_ai.honest(text, facts, question):
            out.update(lines=[x for x in text.splitlines() if x.strip()], worded_by=model, seconds=seconds)
        else:
            out.update(note="The model's wording held a number that is not in the facts, so the app's own words are shown.")
    return page(out)


def what_if(e: Engine, symbol: str, side: Side, entry: Decimal, stop: Decimal, risk_pct: Decimal) -> dict[str, Any]:
    """Another risk per trade, tried out without changing the saved one: the size, the loss at the stop, and bad cases."""
    inst, now = e.states[symbol].inst, now_ms()
    if (entry > stop) != (side is Side.LONG):
        return page({"ok": False, "reason": "The stop is on the wrong side of the entry."})
    ledger = LedgerName.PRACTICE if inst.simulated else LedgerName.PAPER
    a, s = e.account(ledger, now), e.settings
    size = size_position(a["equity"], risk_pct, s.max_leverage, entry, stop, inst)
    units = size.volume * inst.contract_size
    way = abs(entry - stop)
    losses = [
        ("The stop is hit", size.loss_at_stop),
        ("Costs are double", size.loss_at_stop + size.cost_at_stop),
        *((text, size.loss_at_stop + units * way * (times - 1)) for times, text in GOING.values()),
    ]
    cases = [{"name": n, "loss": x, "pct": x / a["equity"] * 100 if a["equity"] > 0 else None} for n, x in losses]
    day_left = a["day_start"] * s.max_daily_loss_pct / 100 - max(a["day_start"] - a["equity"], Decimal(0))
    open_left = a["equity"] * s.max_open_risk_pct / 100 - a["open_risk"]
    return page(
        {
            "ok": size.ok,
            "reason": None if size.ok else SIZE_TEXT.get(size.reason or "", "The size could not be worked out."),
            "volume": size.volume, "volume_name": inst.volume_name,
            "budget": size.risk_budget, "cases": cases, "equity": a["equity"],
            "margin": size.notional / s.max_leverage, "notional": size.notional,
            "day_left_after": day_left - size.loss_at_stop, "open_left_after": open_left - size.loss_at_stop,
            "saved_pct": s.risk_per_trade_pct,
        }
    )  # fmt: skip


def replay(e: Engine, symbol: str, timeframe: str, until: int) -> dict[str, Any]:
    """The chart as it stood at an earlier moment. Everything is worked out again from candles that had closed by then."""
    state, step = e.states[symbol], TIMEFRAMES[timeframe]
    every = state.closed_bars(timeframe)
    bars = [b for b in every if b.ts + step <= until]
    frames = {n: s for n in e.voting(symbol) if (s := e.frame_until(symbol, n, until)) is not None}
    a = analyse(bars, timeframe, frames, state.inst.costs) if bars else None
    return page(
        {
            **views.chart_of(symbol, timeframe, bars, a), "status": "VERIFIED" if a else "UNAVAILABLE",
            "text": "Replay. Nothing after this moment is used.", "until": until,
            "first": every[min(60, len(every) - 1)].ts + step if every else None,
            "last": every[-1].ts + step if every else None,
            "ideas": plan.plans(a, state.inst) if a else [],
        }
    )  # fmt: skip


def envelope(e: Engine, name: str, body: dict[str, Any], units: str, sample: int | None, limits: str) -> dict[str, Any]:
    """What every new answer to Claude carries: when, from where, how many, and what it cannot say."""
    now = now_ms()
    ages = [now - s.quote.ts for s in e.states.values() if s.quote and not s.inst.simulated]
    return page(
        {
            "as_of": now, "source": f"MarketMind {__version__} on this computer", "run_id": f"{name}-{now}", "units": units,
            "sample": sample, "limitations": limits,
            "freshness": {"online": e.online, "newest_quote_age_ms": min(ages) if ages else None}, "data": body,
        }
    )  # fmt: skip


async def for_claude(e: Engine, name: str, symbol: str) -> dict[str, Any]:
    """The narrow answers for the Claude connection. None of them can change anything."""
    if name == "market_snapshot":
        t = today(e)
        t.pop("setups")
        return envelope(e, name, t, "prices in USD, shares in percent", None, "Prices are from OKX, not from your broker.")
    if name == "explain_setup":
        t = what_now(e, now_ms())
        body = {k: t[k] for k in ("action", "best", "reasons", "next")}
        body["setups"] = [s for s in t["setups"] if s["symbol"] == symbol]
        return envelope(e, name, body, "R is the amount at risk", len(body["setups"]),
                        "Allowed means as a paper trade. Past shares are not the chance of this one trade.")  # fmt: skip
    if name == "forecast_history":
        r = await record(e, symbol)
        for h in r["horizons"]:
            h["latest"] = h["latest"][:12]
        done = sum(h["champion"]["done"] for h in r["horizons"])
        return envelope(e, name, r, "shares from 0 to 1, prices in USD", done,
                        "Forecasts made every hour overlap in time. Only `separate` counts as independent.")  # fmt: skip
    if name == "paper_performance":
        r = await reports.made(e, "PAPER", "all")
        r["account"].pop("curve")
        return envelope(e, name, r, "USD and R", r["whole"]["trades"], "Simulated trades on live prices. No real money.")
    if name == "model_comparison":
        m = await models(e)
        return envelope(
            e, name, m, "log score and R", m["duel"]["moments"], "Below 90 days and 200 moments nothing is proven."
        )
    return envelope(e, name, {"jobs": e.duties.keeper.listed(), "errors": e.system_errors(now_ms()),
                              "forecast_note": e.duties.forecast_note}, "none", None, "Shows this app only.")  # fmt: skip
