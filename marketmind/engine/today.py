"""The answer to "what now?": look at a setup, or wait, why, and what has to change first."""

from __future__ import annotations

from dataclasses import asdict
from decimal import Decimal
from typing import TYPE_CHECKING, Any

from marketmind.core.clock import gold_market_open
from marketmind.core.settings import DRAWDOWN_REVIEW
from marketmind.core.types import Setup
from marketmind.engine import plan, shadow
from marketmind.ledger.ledger import LedgerName
from marketmind.risk.gate import GateResult
from marketmind.strategy.signals import STRATEGIES

if TYPE_CHECKING:
    from marketmind.engine.app import Engine

NEXT = {
    "SYSTEM_HEALTH": "Wait until the app reports healthy for 30 seconds. The Health screen shows which part has trouble.",
    "KILL_SWITCH": 'Press "Allow new trades" at the top of the screen, when you are ready.',
    "INSTRUMENT_ALLOWED": "Turn on crypto paper trading in Settings.",
    "DATA_FRESH": "Live prices have to come back. The app connects again by itself.",
    "DATA_QUALITY": "The data has to pass its checks again. This usually takes less than a minute.",
    "MARKET_HOURS": "The main gold market has to open: Sunday 18:00 to Friday 17:00 in New York, with a break at 17:00.",
    "NEWS_CHECKED": "Look at an economic calendar and confirm it on the News screen.",
    "NEWS_WINDOW": "The time around the news has to pass.",
    "SETUP_CURRENT": "A new signal has to come. This one is over.",
    "LEVELS_VALID": "A new signal has to come. Price already passed this one's stop or target.",
    "COST_SHARE": "A signal with a wider stop is needed, or a smaller spread.",
    "TARGET_WORTH": "A signal with a farther target is needed.",
    "POSITION_SIZE": "The stop has to be nearer, or the account bigger. The app never rounds a size up.",
    "TRADE_RISK": "The planned loss has to fit your limit.",
    "DAILY_LOSS": "The next day has to start (midnight UTC).",
    "WEEKLY_LOSS": "The last seven days have to look better. Until then, rest.",
    "DRAWDOWN": "Look at what went wrong, then start the count again in Settings.",
    "OPEN_RISK": "An open trade has to close first.",
    "GROUP_RISK": "A trade in a linked market has to close first.",
    "OPEN_TRADES": "An open trade has to close first.",
    "RELATED_MARKET": "The trade in the linked market has to close first.",
}
LOOKED_AT = ("1h", "4h")


def _setup(e: Engine, s: Setup, g: GateResult) -> dict[str, Any]:
    inst = e.states[s.symbol].inst
    return {
        "id": s.id, "symbol": s.symbol, "market": inst.name, "timeframe": s.timeframe, "strategy": s.strategy,
        "strategy_name": STRATEGIES[s.strategy].name, "side": s.side, "reason": s.reason, "entry": g.entry or s.entry,
        "stop": s.stop, "target": s.target, "score": s.score, "decimals": inst.decimals, "expires_ts": s.expires_ts,
        "earned": plan.earned(s.strategy, inst), "blocker": asdict(g.primary) if g.primary else None,
        "next": NEXT.get(g.primary.code, "") if g.primary else "", "expected": expected(e, s),
    }  # fmt: skip


def expected(e: Engine, s: Setup) -> dict[str, Any]:
    """What this idea did on this kind of market in the long check. Past shares, not the chance of this one trade."""
    found = plan.long_check()["ideas"][s.strategy]["groups"][plan.market_group(e.states[s.symbol].inst)]
    keys = ("trades", "win_rate", "mean_r", "low", "high", "average_win", "average_loss")
    loss, win = -found["average_loss"], found["average_win"]
    return {**{k: found[k] for k in keys}, "needed": loss / (win + loss)}


def _full(a: dict[str, Decimal], e: Engine) -> tuple[tuple[Decimal, Decimal, str, str], ...]:
    """Limits that stop every new trade, so the owner hears about them before a signal comes."""
    s, now = e.settings, a["equity"]
    return (
        (a["day_start"] - now, a["day_start"] * s.max_daily_loss_pct / 100, "Today's loss limit is used up.", "DAILY_LOSS"),
        (a["week_start"] - now, a["week_start"] * s.max_weekly_loss_pct / 100, "This week's loss limit is used up.",
         "WEEKLY_LOSS"),
        (a["peak"] - now, a["peak"] * s.max_drawdown_pct / 100, "The account fell too far from its best.", "DRAWDOWN"),
    )  # fmt: skip


def _market(e: Engine, symbol: str, now: int) -> dict[str, Any]:
    state = e.states[symbol]
    quote = state.quote
    price = float(quote.mid) if quote else None
    a = e.analysis(symbol, "1h")
    waits = []
    for timeframe in LOOKED_AT:
        found = next((p for p in e.plans(symbol, timeframe) if p["id"] == e.settings.auto_idea and p["fits"]), None)
        if found is None:
            continue
        for x in found["levels"]:
            away = (x["price"] / price - 1) * 100 if price else None
            waits.append({"timeframe": timeframe, "side": x["side"], "price": x["price"], "away_pct": away})
    waits.sort(key=lambda w: abs(w["away_pct"]) if w["away_pct"] is not None else 1e9)
    return {
        "symbol": symbol, "name": state.inst.name, "decimals": state.inst.decimals, "price": price,
        "live": bool(quote and state.connected and now - quote.ts < 15_000), "message": state.message,
        "quote_age_ms": now - quote.ts if quote else None,
        "open": not state.inst.is_gold or gold_market_open(now),
        "kind": shadow.market_now(a.context) if a else shadow.UNKNOWN, "waits": waits[:2],
    }  # fmt: skip


def today(e: Engine, now: int) -> dict[str, Any]:
    wanted = e.settings.watchlist
    judged = [(s, e.judge(s, now)) for s in e.setups.values() if s.symbol in wanted and not e.taken(s) and not e.late(s, now)]
    # Ideas that came out ahead first, then the ones that are allowed, then the best score.
    judged.sort(key=lambda x: (not plan.earned(x[0].strategy, e.states[x[0].symbol].inst), x[1].primary is not None,
                               -(x[0].score or 0), x[0].id))  # fmt: skip
    rows = [_setup(e, s, g) for s, g in judged]
    good = [r for r in rows if r["earned"] and r["blocker"] is None]
    account = e.account(LedgerName.PAPER, now)
    fall = (account["peak"] - account["equity"]) / account["peak"] * 100 if account["peak"] > 0 else None
    reasons, steps = [], []
    if not good:
        if e.settings.kill_switch:
            reasons.append("You pressed the stop switch.")
            steps.append(NEXT["KILL_SWITCH"])
        for spent, limit, text, code in _full(account, e):
            if spent >= limit > 0:
                reasons.append(text)
                steps.append(NEXT[code])
        for r in rows:
            if r["blocker"] and r["earned"]:
                reasons.append(f"{r['strategy_name']} on {r['market']}: {r['blocker']['message']}")
                steps.append(r["next"])
        if not any(r["earned"] for r in rows):
            reasons.append("No idea that came out ahead in the long check has a fresh signal right now.")
            steps.append("A candle has to close outside its range. The nearest prices are in the list of markets.")
    return {
        "now": now, "action": "LOOK" if good else "WAIT", "best": good[0] if good else None, "setups": rows[:6],
        "reasons": list(dict.fromkeys(reasons))[:4], "next": list(dict.fromkeys(steps))[:4],
        "markets": [_market(e, s, now) for s in wanted], "account": account, "fall_pct": fall,
        "review": fall is not None and fall >= DRAWDOWN_REVIEW,
    }  # fmt: skip
