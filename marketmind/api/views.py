"""Read-only pictures of the engine's state for the screen, the exports and Claude."""

from __future__ import annotations

import csv
import io
import json
import math
import platform
import zipfile
from dataclasses import asdict
from decimal import Decimal
from enum import Enum
from typing import Any

import numpy as np

from marketmind import __version__
from marketmind.core.clock import gold_market_open, now_ms, sessions, utc_day
from marketmind.core.instruments import INSTRUMENTS
from marketmind.core.logs import RECENT, redact
from marketmind.core.types import TIMEFRAMES, Bar, Side
from marketmind.data import cftc, history
from marketmind.engine import insight
from marketmind.engine import plan as plans
from marketmind.engine.analysis import Analysis
from marketmind.engine.app import Engine
from marketmind.engine.market import CHANNEL_NAMES
from marketmind.evidence.readings import combine
from marketmind.features.indicators import INDICATORS
from marketmind.ledger.ledger import LedgerName
from marketmind.paper import broker
from marketmind.research import indicators as lab
from marketmind.risk.sizing import size_position
from marketmind.strategy.signals import STRATEGIES

CHART_BARS = 600


def clean(x: Any) -> Any:
    """JSON-safe: money as text, unknown numbers as null, never as zero."""
    if isinstance(x, Decimal):
        return format(x, "f") if x.is_finite() else None
    if isinstance(x, float | np.floating):
        return float(x) if math.isfinite(x) else None
    if isinstance(x, np.integer):
        return int(x)
    if isinstance(x, Enum):
        return x.value
    if isinstance(x, dict):
        return {str(k): clean(v) for k, v in x.items()}
    if isinstance(x, list | tuple | set | frozenset):
        return [clean(v) for v in x]
    if isinstance(x, np.ndarray):
        return [clean(v) for v in x.tolist()]
    return x


SOURCES = {"okx": "OKX", "demo": "Made up by the app", "mt5": "MetaTrader 5"}


def page(x: dict[str, Any]) -> dict[str, Any]:
    result: dict[str, Any] = clean(x)
    return result


def instrument(e: Engine, symbol: str, now: int) -> dict[str, Any]:
    state = e.states[symbol]
    i = state.inst
    quote = state.quote
    day = [b for b in state.bars.get("15m", []) if b.ts >= now - 86_400_000]
    last = float(quote.mid) if quote else None
    change = (last / day[0].open - 1) if last and day else None
    channels = []
    for name in CHANNEL_NAMES:
        status, text = state.status(name, now)
        channels.append({"id": name, "name": CHANNEL_NAMES[name], "status": status, "text": text})
    return {
        "symbol": symbol, "name": i.name, "note": i.note, "source": SOURCES[i.source], "kind": i.kind, "unit": i.unit,
        "decimals": i.decimals, "simulated": i.simulated, "is_gold": i.is_gold, "is_crypto": i.is_crypto,
        "volume_name": i.volume_name, "contract_size": i.contract_size, "message": state.message,
        "bid": quote.bid if quote else None, "ask": quote.ask if quote else None,
        "quote_ts": quote.ts if quote else None, "change_24h": change, "channels": channels,
        "closes": [b.close for b in day][::4],
        "costs": {"name": i.costs.name, "fee_bps": i.costs.fee_bps, "slippage": i.costs.slippage,
                  "assumed_spread": i.costs.assumed_spread, "holding_bps_per_8h": i.costs.holding_bps_per_8h},
        "forecast": e.current_forecast(symbol, now),
        "market_open": not i.is_gold or i.simulated or gold_market_open(now),
    }  # fmt: skip


def overview(e: Engine) -> dict[str, Any]:
    now, news = now_ms(), e.desk.news
    confirmed, covered = e.settings.news_checked_day == utc_day(now), news.covers(now)
    block = e.settings.news_block_minutes * 60_000
    ahead = next(({"ts": ts, "name": name} for ts, name in news.big() if ts + block > now), None)
    return page(
        {
            "now": now, "version": __version__, "settings": e.settings.model_dump(),
            "instruments": [instrument(e, s, now) for s in e.states],
            "accounts": {n: e.account(n, now) for n in (LedgerName.PAPER, LedgerName.PRACTICE)},
            "setups": len(e.setups), "system_errors": e.system_errors(now), "sessions": sessions(now),
            "gold_open": gold_market_open(now),
            "news_checked": confirmed or covered, "news_by_app": covered, "next_news": ahead,
            "events": [dict(r) for r in e.db.execute("SELECT * FROM events WHERE ts > ? ORDER BY ts", (now - 86_400_000,))],
            "alerts": [dict(r) for r in e.db.execute("SELECT * FROM alerts ORDER BY id DESC LIMIT 50")],
            "job": e.job, "notices": list(e.notices)[-30:], "online": e.online,
        }
    )  # fmt: skip


def chart(e: Engine, symbol: str, timeframe: str) -> dict[str, Any]:
    now = now_ms()
    state = e.states[symbol]
    status, text = state.bars_status(timeframe, now)
    return page({**chart_of(symbol, timeframe, state.bars.get(timeframe, []), e.analysis(symbol, timeframe)),
                 "status": status, "text": text})  # fmt: skip


def chart_of(symbol: str, timeframe: str, every: list[Bar], a: Analysis | None) -> dict[str, Any]:
    """Candles and lines. Shared by the live chart and the replay, so both are drawn from the same sums."""
    bars = every[-CHART_BARS:]
    out: dict[str, Any] = {
        "symbol": symbol, "timeframe": timeframe, "step": TIMEFRAMES[timeframe],
        "bars": [[b.ts, b.open, b.high, b.low, b.close, b.volume, b.closed] for b in bars],
        "lines": {}, "events": [], "profile": None, "vwap": None, "state": None,
    }  # fmt: skip
    if a and bars:
        first = bars[0].ts
        keep = a.context.s.ts >= first
        v = a.context.v
        lines = ("middle", "upper", "lower", "keltner_upper", "keltner_lower", "donchian_upper", "donchian_lower",
                 "ema_fast", "ema_slow", "bandwidth", "percent_b", "atr")  # fmt: skip
        out["line_ts"] = a.context.s.ts[keep]
        out["lines"] = {name: getattr(v, name)[keep] for name in lines}
        out["events"] = [ev.to_dict() for ev in a.context.events if ev.confirm_ts >= first]
        out["profile"] = asdict(a.profile) if a.profile else None
        out["vwap"], out["state"] = a.vwap, a.state
    return out


def plan(e: Engine, symbol: str, timeframe: str) -> dict[str, Any]:
    """Everything the trade chart draws besides the candles."""
    verdicts = _latest_verdicts(e)
    ideas = [
        {**p, "research": verdicts.get(f"{symbol}|{p['id']}|{timeframe}", "NOT_TESTED")} for p in e.plans(symbol, timeframe)
    ]
    return page({"symbol": symbol, "timeframe": timeframe, "ideas": ideas})


def indicators(e: Engine, symbol: str, timeframe: str) -> dict[str, Any]:
    """What all indicators say on one chart, what following them did there, and what it did over many years."""
    seen = e.insight(symbol, timeframe)
    check = lab.check()
    inst = e.states[symbol].inst
    a = e.analysis(symbol, timeframe)
    return page(
        {
            "symbol": symbol, "timeframe": timeframe, "group": "gold" if inst.is_gold else "crypto", "check": check,
            "since": int(a.context.s.ts[0]) if a else None, "costs": inst.costs.name, "rows": seen.rows if seen else [],
            "about": [{k: getattr(i, k) for k in ("id", "name", "kind", "what", "signal")} for i in INDICATORS.values()],
        }
    )  # fmt: skip


def indicator_lines(e: Engine, symbol: str, timeframe: str, indicator: str) -> dict[str, Any]:
    """What one indicator looks like on the candles of one chart, from the code that was tested."""
    a, ind = e.analysis(symbol, timeframe), INDICATORS[indicator]
    lines = ind.lines(a.context.s) if a else {}
    return page(
        {
            "symbol": symbol, "timeframe": timeframe, "id": indicator, "levels": ind.levels,
            "ts": a.context.s.ts[-CHART_BARS:] if a else [], "lines": {k: v[-CHART_BARS:] for k, v in lines.items()},
        }
    )  # fmt: skip


FRAME_NAMES = tuple(t for t in TIMEFRAMES if t != "1m")


def frames(e: Engine, symbol: str) -> dict[str, Any]:
    """Every candle length of one market in one table."""
    now, rows = now_ms(), []
    for name in FRAME_NAMES:
        status, text = e.states[symbol].bars_status(name, now)
        seen = e.insight(symbol, name)
        breaks = [p["last_break"] for p in e.plans(symbol, name) if p.get("last_break")]
        rows.append(
            {"timeframe": name, "status": status, "text": text, **(seen.frame if seen else {"trend": 0}),
             "ready": seen is not None, "last_break": breaks[0] if breaks else None}
        )  # fmt: skip
    ready = [r for r in rows if r["ready"]]
    return page({"symbol": symbol, "frames": rows, "agreement": insight.agreement(ready)})


def expect(idea: str, risk_pct: Decimal) -> dict[str, Any]:
    return page(insight.expect(idea, float(risk_pct)))


def live(e: Engine, symbol: str, since_trade: int) -> dict[str, Any]:
    now = now_ms()
    state = e.states[symbol]
    quote = state.quote
    status, text = state.status("book", now)
    top = state.book.top(25)
    fresh = [t for t in state.flow.trades if t.id > since_trade][-60:]
    last = state.bars.get("1m", [])[-1:]
    return page(
        {
            "symbol": symbol, "now": now, "bid": quote.bid if quote else None, "ask": quote.ask if quote else None,
            "quote_ts": quote.ts if quote else None,
            "book": {"status": status, "text": text, "state": state.book.state, "gaps": state.book.gaps,
                     "bids": top[0] if top else [], "asks": top[1] if top else [], "imbalance": state.book.imbalance(10),
                     "walls": e.walls.get(symbol, [])[:6]},
            "trades": [[t.id, t.ts, t.price, t.qty, t.buy] for t in fresh],
            "minute": [[b.ts, b.open, b.high, b.low, b.close, b.volume, b.closed] for b in last],
            "heat": _heat(list(state.heat)[-1:]), "notices": list(e.notices)[-10:],
        }
    )  # fmt: skip


def _heat(columns: list[Any]) -> list[Any]:
    return [[c.ts, c.mid, c.bids, c.asks] for c in columns]


def heat(e: Engine, symbol: str) -> dict[str, Any]:
    return page({"columns": _heat(list(e.states[symbol].heat)[-600:])})


def flow(e: Engine, symbol: str, timeframe: str) -> dict[str, Any]:
    now = now_ms()
    state = e.states[symbol]
    statuses = {}
    for name in ("trades", "open_interest", "funding", "liquidations"):
        status, text = state.status(name, now)
        statuses[name] = {"status": status, "text": text}
    bars = state.flow.bars(TIMEFRAMES[timeframe])[-24:]
    candles = {b.ts: b for b in state.bars.get(timeframe, [])[-60:]}
    large = state.flow.large_trades()
    return page(
        {
            "status": statuses, "bucket": state.price_bucket(), "started_ts": state.flow.started_ts,
            "footprint": [
                {"ts": b.ts, "buy": b.buy, "sell": b.sell, "levels": sorted([p, *v] for p, v in b.levels.items()),
                 "open": candles[b.ts].open if b.ts in candles else None,
                 "close": candles[b.ts].close if b.ts in candles else None}
                for b in bars
            ],
            "running_delta": state.flow.running_delta()[-360:],
            "large_from": large[0] if large else None,
            "large": [[t.id, t.ts, t.price, t.qty, t.buy] for t in large[1][-40:]] if large else [],
            "open_interest": list(state.open_interest)[-300:], "funding_rate": state.funding_rate,
            "funding_next_ts": state.funding_next_ts,
            "liquidations": [[x.ts, x.price, x.qty, x.long] for x in list(state.liquidations)[-200:]],
        }
    )  # fmt: skip


def evidence(e: Engine, symbol: str, timeframe: str) -> dict[str, Any]:
    readings = e.readings(symbol, timeframe, now_ms())
    return page(
        {
            "symbol": symbol,
            "timeframe": timeframe,
            "groups": combine(readings),
            "readings": [asdict(r) for r in readings],
        }
    )


def _latest_verdicts(e: Engine) -> dict[str, str]:
    """The newest study of the same market with that market's own costs. A gold study says nothing about Bitcoin."""
    rows = e.db.execute("SELECT symbol, cost_profile, strategy, timeframe, body FROM research ORDER BY id").fetchall()
    out = {}
    for r in rows:
        data, costs = INSTRUMENTS[r["symbol"]], INSTRUMENTS[r["cost_profile"]]
        if data is costs or (data.is_gold and costs.is_gold):
            out[f"{costs.symbol}|{r['strategy']}|{r['timeframe']}"] = json.loads(r["body"])["verdict"]
    return out


def setups(e: Engine) -> dict[str, Any]:
    now = now_ms()
    verdicts = _latest_verdicts(e)
    out = []
    # Ideas that came out ahead first, then the newest.
    ahead = {s.id: plans.earned(s.strategy, e.states[s.symbol].inst) for s in e.setups.values()}
    for s in sorted(e.setups.values(), key=lambda x: (not ahead[x.id], -x.created_ts, x.id)):
        g = e.judge(s, now)
        strategy = STRATEGIES[s.strategy]
        readings = e.readings(s.symbol, s.timeframe, now)
        start = float(g.entry or s.entry)
        out.append(
            {
                **asdict(s), "strategy_name": strategy.name, "idea": strategy.idea,
                "instrument": e.states[s.symbol].inst.name, "decimals": e.states[s.symbol].inst.decimals,
                "simulated": e.states[s.symbol].inst.simulated, "volume_name": e.states[s.symbol].inst.volume_name,
                "verdict": g.verdict, "primary": asdict(g.primary) if g.primary else None,
                "checks": [asdict(c) for c in g.checks], "live_entry": g.entry,
                "size": asdict(g.size) if g.size and g.size.ok else None,
                "research": verdicts.get(f"{s.symbol}|{s.strategy}|{s.timeframe}", "NOT_TESTED"),
                "long_check": plans.checked(s.strategy, e.states[s.symbol].inst), "taken": e.taken(s), "late": e.late(s, now),
                "half_price": start + s.half * (start - s.stop) if s.half else None,
                "groups": combine(readings), "readings": [asdict(r) for r in readings],
            }
        )  # fmt: skip
    ideas = [
        {"id": s.id, "name": s.name, "idea": s.idea, "filter": s.filter_name, "timeframes": s.timeframes}
        for s in STRATEGIES.values()
    ]
    return page({"setups": out, "strategies": ideas})


def paper(e: Engine, ledger: LedgerName) -> dict[str, Any]:
    now = now_ms()
    open_rows = []
    for t in e.broker.open_trades(ledger):
        state = e.states[t.symbol]
        row = e.db.execute("SELECT note, reason FROM trades WHERE id = ?", (t.id,)).fetchone()
        fresh = state.quote is not None and now - state.quote.ts <= 15_000
        open_rows.append(
            {
                **asdict(t), "name": state.inst.name, "decimals": state.inst.decimals, "note": row["note"],
                "reason": row["reason"], "volume_name": state.inst.volume_name,
                "price": (state.quote.bid if t.is_long else state.quote.ask) if state.quote and fresh else None,
                "floating": broker.floating(t, state.quote, now, state.inst) if state.quote and fresh else None,
            }
        )  # fmt: skip
    pictures = {r[0] for r in e.db.execute("SELECT trade_id FROM pictures")}
    closed = [
        {
            **{k: r[k] for k in r.keys() if k != "evidence"},  # noqa: SIM118
            "picture": r["id"] in pictures,
            "name": e.states[r["symbol"]].inst.name, "decimals": e.states[r["symbol"]].inst.decimals,
            "net": Decimal(r["gross"]) - Decimal(r["costs"]),
            "r": float((Decimal(r["gross"]) - Decimal(r["costs"])) / Decimal(r["risk"])),
        }
        for r in e.db.execute(
            "SELECT * FROM trades WHERE ledger = ? AND status = 'CLOSED' ORDER BY closed_ts DESC, id DESC", (ledger.value,)
        )
    ]  # fmt: skip
    total, curve = Decimal(0), []
    for t2 in e.ledger.entries(ledger):
        total += t2.amount
        curve.append([t2.ts, total])
    nets = [c["net"] for c in closed]
    wins, losses = [n for n in nets if n > 0], [n for n in nets if n < 0]
    stats = {
        "closed": len(nets), "net": sum(nets, Decimal(0)),
        "win_rate": len(wins) / len(nets) if nets else None,
        "average_win": sum(wins, Decimal(0)) / len(wins) if wins else None,
        "average_loss": sum(losses, Decimal(0)) / len(losses) if losses else None,
        "average_r": sum(c["r"] for c in closed) / len(closed) if closed else None,
        "costs": sum((Decimal(c["costs"]) for c in closed), Decimal(0)),
    }  # fmt: skip
    return page(
        {
            "ledger": ledger,
            "account": e.account(ledger, now),
            "open": open_rows,
            "closed": closed[:300],
            "stats": stats,
            "curve": curve[-1000:],
        }
    )


def records(e: Engine) -> dict[str, Any]:
    out: dict[str, Any] = {"holdings": [], "ledgers": {}}
    prices = {"BTC": e.states["BTC-PERP"].quote, "ETH": e.states["ETH-PERP"].quote}
    for h in e.ledger.holdings():
        quote = prices.get(h.asset)
        value = h.quantity * quote.mid if quote else None
        out["holdings"].append(
            {"asset": h.asset, "quantity": h.quantity, "cost": h.cost, "average_price": h.average_price,
             "value": value, "gain": value - h.cost if value is not None else None}
        )  # fmt: skip
    for name in LedgerName:
        entries = e.ledger.entries(name)
        reversed_ids = {t.reverses for t in entries if t.reverses is not None}
        out["ledgers"][name.value] = {
            "balance": e.ledger.balance(name), "intact": e.ledger.verify(name), "count": len(entries),
            "entries": [
                {"id": t.id, "seq": t.seq, "kind": t.kind, "amount": t.amount, "ts": t.ts, "note": t.note, "meta": t.meta,
                 "reversed": t.id in reversed_ids, "hash": t.hash[:12]}
                for t in reversed(entries[-300:])
            ],
        }  # fmt: skip
    return page(out)


def research(e: Engine) -> dict[str, Any]:
    data = []
    for symbol, state in e.states.items():
        if state.inst.source == "okx":
            bars, first, last = history.stored(e.market_db, symbol)
            data.append({"symbol": symbol, "name": state.inst.name, "bars": bars, "first_ts": first, "last_ts": last})
    ids = [r[0] for r in e.db.execute("SELECT id FROM research ORDER BY id DESC LIMIT 60")]
    results = [_study_line(e, i) for i in ids]
    ideas = [
        {"id": s.id, "name": s.name, "idea": s.idea, "filter": s.filter_name, "timeframes": s.timeframes}
        for s in STRATEGIES.values()
    ]
    trials = e.tries()
    check = plans.long_check()
    return page(
        {
            "data": data,
            "results": results,
            "strategies": ideas,
            "trials": trials,
            "job": e.job,
            "long_check": check,
            "dial": plans.win_dial(),
        }
    )


def _study_line(e: Engine, study_id: int) -> dict[str, Any]:
    """The outcome of one test in a few numbers. A finished test never changes, so it is read only once."""
    line = e.study_lines.get(study_id)
    if line is None:
        s = study(e, study_id)
        keys = ("id", "ts", "symbol", "cost_symbol", "strategy", "timeframe", "verdict", "chance_real")
        idea = {k: s["table"]["idea"][k] for k in ("trades", "mean_r", "low", "high")}
        line = e.study_lines[study_id] = {**{k: s[k] for k in keys}, **idea}
    return line


def study(e: Engine, study_id: int) -> dict[str, Any]:
    r = e.db.execute("SELECT * FROM research WHERE id = ?", (study_id,)).fetchone()
    if r is None:
        raise LookupError("There is no such test.")
    body = json.loads(r["body"])
    return page({"id": r["id"], "ts": r["ts"], "symbol": r["symbol"], "cost_symbol": r["cost_profile"], **body})


def large_traders(e: Engine) -> dict[str, Any]:
    now = now_ms()
    weeks = [w for w in e.cot if w.known_ts <= now]
    return page(
        {
            "error": e.cot_error, "rank": cftc.net_rank(weeks),
            "weeks": [[w.ts, w.funds_long, w.funds_short, w.funds_net, w.open_interest] for w in weeks],
        }
    )  # fmt: skip


def calculator(e: Engine, symbol: str, equity: Decimal, risk_pct: Decimal, entry: Decimal, stop: Decimal) -> dict[str, Any]:
    inst = e.states[symbol].inst
    r = size_position(equity, risk_pct, e.settings.max_leverage, entry, stop, inst)
    side = Side.LONG if entry > stop else Side.SHORT
    return page({**asdict(r), "ok": r.ok, "side": side, "volume_name": inst.volume_name, "costs": inst.costs.name})


def diagnostics(e: Engine) -> dict[str, Any]:
    now = now_ms()
    crashes = sorted((e.folder / "crashes").glob("*.json"))[-5:] if (e.folder / "crashes").exists() else []
    size = sum(f.stat().st_size for f in e.folder.glob("*.db*"))
    return page(
        {
            "now": now, "version": __version__, "system": platform.platform(), "python": platform.python_version(),
            "uptime_ms": now - e.started_ts, "loop_ms": round(e.lag_ms, 2), "system_errors": e.system_errors(now),
            "tasks": [{"name": n, "running": not t.done()} for n, t in e._tasks.items()],
            "feeds": [
                {"symbol": s, "name": st.inst.name, "connected": st.connected, "message": st.message,
                 "book": st.book.state, "gaps": st.book.gaps, "trades": len(st.flow.trades),
                 "quote_age_ms": now - st.quote.ts if st.quote else None}
                for s, st in e.states.items()
            ],
            "recording": e.recorder.usage(), "database_bytes": size, "crashes": [c.name for c in crashes],
            "log": [json.loads(x) for x in list(RECENT)[-60:]],
        }
    )  # fmt: skip


def _cell(x: Any) -> Any:
    """Text that a spreadsheet would run as a formula is made harmless."""
    return "'" + x if isinstance(x, str) and x[:1] in "=+-@\t\r" and not _is_number(x) else x


def _is_number(x: str) -> bool:
    try:
        float(x)
    except ValueError:
        return False
    return True


def export_csv(e: Engine, kind: str) -> str:
    queries = {
        "trades": "SELECT id, ledger, symbol, strategy, timeframe, side, volume, entry, stop, target, risk, opened_ts, "
        "closed_ts, exit, exit_reason, gross, costs, note FROM trades ORDER BY id",
        "records": "SELECT ledger, seq, kind, amount, ts, note, meta, hash FROM ledger ORDER BY ledger, seq",
    }
    rows = e.db.execute(queries[kind]).fetchall()
    out = io.StringIO()
    w = csv.writer(out)
    if rows:
        w.writerow(rows[0].keys())
        w.writerows([_cell(x) for x in r] for r in rows)
    return out.getvalue()


def debug_bundle(e: Engine) -> bytes:
    """Logs, settings and health for getting help. The MT5 account number and server are left out."""
    settings = {k: v for k, v in e.settings.model_dump(mode="json").items() if k not in ("mt5_login", "mt5_server")}
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("settings.json", json.dumps(settings, indent=1))
        z.writestr("health.json", json.dumps(diagnostics(e), indent=1))
        z.writestr("research.json", json.dumps(research(e)["results"][:10], indent=1))
        for path in [*e.folder.glob("logs/*.log"), *e.folder.glob("crashes/*.json")]:
            z.writestr(path.name, redact(path.read_text(encoding="utf-8", errors="replace"))[-2_000_000:])
    return out.getvalue()


def history_check(e: Engine, symbol: str) -> dict[str, Any]:
    return page(history.check(history.load(e.market_db, symbol)).to_dict())
