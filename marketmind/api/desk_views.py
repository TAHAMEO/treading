"""What the News, Prediction, Risk and Connections screens show, and what Claude reads about them."""

from __future__ import annotations

from dataclasses import asdict
from decimal import Decimal
from typing import Any

from marketmind.api.views import page
from marketmind.core.clock import gold_market_open, now_ms, utc_day
from marketmind.engine import plan
from marketmind.engine.app import Engine
from marketmind.ledger.ledger import LedgerName
from marketmind.news import feeds, tone
from marketmind.research import journal as own
from marketmind.risk import report

TONE_RECORD = {"headlines": 27_706, "days": 885, "same_day": 0.701, "next_day": 0.55, "always_up": 0.531}
"""Gold headlines of 2016 to 2026 against the gold price: how often the day's tone agreed with that day and with the next."""


def news(e: Engine) -> dict[str, Any]:
    now, read = now_ms(), e.desk.news
    told = {m: [feeds.told(h) for h in rows] for m, rows in read.headlines.items()}
    known = feeds.effects()["events"]
    block = e.settings.news_block_minutes * 60_000
    big = [(ts, name) for ts, name in read.big() if ts + block > now]
    return page(
        {
            "now": now, "on": e.settings.read_news and e.online, "covered": read.covers(now), "calendar_ts": read.events_ts,
            "headlines_ts": read.headlines_ts, "errors": read.errors, "block_minutes": e.settings.news_block_minutes,
            "confirmed": e.settings.news_checked_day == utc_day(now),
            "calendar": [{**asdict(x), "stops": x.stops_trades, "effect": known.get(x.name)} for x in read.events],
            "next": {"ts": big[0][0], "name": big[0][1], "blocking": big[0][0] - block <= now} if big else None,
            "headlines": told, "summary": {m: feeds.summary(rows, now) for m, rows in told.items()},
            "mood": read.mood, "record": TONE_RECORD, "measured": feeds.effects()["measured"],
            "own": [dict(r) for r in e.db.execute("SELECT * FROM events WHERE ts > ? ORDER BY ts", (now - 86_400_000,))],
        }
    )  # fmt: skip


def prediction(e: Engine, symbol: str) -> dict[str, Any]:
    inst, now = e.states[symbol].inst, now_ms()
    found = e.prediction(symbol)
    note = ""
    if inst.simulated:
        note = "Practice prices are made up, so there is nothing to predict. Pick a real market."
    elif found is None:
        note = "Not enough candles yet. This needs about two weeks of 1-hour candles and some of every bigger length."
    elif inst.is_gold and not gold_market_open(now):
        note = "The main gold market is closed. The prediction learned from open hours, so do not trust it now."
    read = e.desk.news
    last = max((h["until"] for h in found["horizons"]), default=now) if found else now
    ahead = [{"ts": x.ts, "name": x.name} for x in read.events if x.stops_trades and now < x.ts <= last]
    market = tone.GOLD if inst.is_gold else tone.COIN
    told = [feeds.told(h) for h in read.headlines.get(market, [])]
    return page(
        {
            "symbol": symbol, "decimals": inst.decimals, "found": found, "note": note, "big_news": ahead,
            "headlines": feeds.summary(told, now) if told else None,
        }
    )  # fmt: skip


def risk(e: Engine, ledger: LedgerName) -> dict[str, Any]:
    now, s = now_ms(), e.settings
    a = e.account(ledger, now)
    positions = []
    for t in e.broker.open_trades(ledger):
        state = e.states[t.symbol]
        price = state.quote.mid if state.quote else t.entry
        positions.append(
            report.Position(
                t.symbol, state.inst.name, t.is_long, float(t.units), float(price), float(t.stop), float(t.open_risk)
            )
        )  # fmt: skip
    simulated = ledger is LedgerName.PRACTICE
    series = {
        symbol: a1.context.s
        for symbol, state in e.states.items()
        if state.inst.simulated == simulated and (a1 := e.analysis(symbol, "1h")) is not None
    }

    def limit(name: str, used: Decimal, pct: Decimal, of: Decimal, what: str) -> dict[str, Any]:
        most = of * pct / 100
        used = max(used, Decimal(0))
        return {"name": name, "used": used, "limit": most, "share": used / most if most > 0 else None, "what": what}

    limits = [
        limit("Today", a["day_start"] - a["equity"], s.max_daily_loss_pct, a["day_start"],
              "Lost since midnight UTC. At the limit, no new paper trade opens until tomorrow."),
        limit("Seven days", a["week_start"] - a["equity"], s.max_weekly_loss_pct, a["week_start"],
              "Lost in the last seven days. At the limit, new paper trades wait until the week is better."),
        limit("From the top", a["peak"] - a["equity"], s.max_drawdown_pct, a["peak"],
              "The fall from the account's best point. At the limit, paper trading pauses until you start again."),
        limit("Open trades", a["open_risk"], s.max_open_risk_pct, a["equity"],
              "What all open trades together lose if every stop is hit."),
    ]  # fmt: skip
    ideas = {k: v["all"] for k, v in plan.long_check()["ideas"].items()}
    out = report.report(positions, float(a["equity"]), series, limits, ideas)
    names = {symbol: e.states[symbol].inst.name for symbol in e.states}
    return page({"ledger": ledger, "names": names, "risk_per_trade_pct": s.risk_per_trade_pct, **out})


def connections(e: Engine) -> dict[str, Any]:
    now, desk = now_ms(), e.desk
    rows = []
    for symbol, (bid, ask) in desk.prices.items():
        inst, quote = e.states[symbol].inst, e.states[symbol].quote
        ours = float(quote.mid) if quote and now - quote.ts < 60_000 else None
        theirs = (bid + ask) / 2
        rows.append(
            {
                "symbol": symbol, "name": inst.name, "decimals": inst.decimals, "ours": ours, "bid": bid, "ask": ask,
                "gap_pct": (theirs / ours - 1) * 100 if ours else None, "same": not inst.is_gold,
            }
        )  # fmt: skip
    mt5 = e.states["XAUUSD"]
    return page(
        {
            "online": e.online,
            "binance": {
                "prices": rows, "prices_ts": desk.prices_ts, "prices_error": desk.prices_error, "has_key": desk.has_key,
                "account": asdict(desk.account) if desk.account else None, "account_error": desk.account_error,
            },
            "mt5": {
                "on": e.settings.mt5_enabled, "connected": mt5.connected, "message": mt5.message,
                "symbol": e.settings.mt5_symbol, "exness": "exness" in e.settings.mt5_server.lower(),
                "account": mt5.account,
            },
        }
    )  # fmt: skip


def journal(e: Engine) -> dict[str, Any]:
    rows = e.own_trades()
    last = [asdict(t) for t in rows[-100:]][::-1]
    return page({"trades": last, "review": own.review(rows) if rows else None})
