"""The safety gate. Every check runs in a fixed order; the first failure is the main reason.

Any error in any check means BLOCKED. ELIGIBLE only ever means "allowed as a paper trade".
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from dataclasses import dataclass
from decimal import Decimal

from marketmind.core.clock import gold_market_open, utc_day
from marketmind.core.instruments import Instrument
from marketmind.core.settings import Settings
from marketmind.core.types import Quote, Side, Verdict
from marketmind.risk.sizing import ZERO, SizeResult, cost_per_unit, size_position

log = logging.getLogger("marketmind.gate")
MAX_QUOTE_AGE_MS = 15_000


@dataclass(frozen=True, slots=True)
class GateInput:
    now: int
    inst: Instrument
    settings: Settings
    system_errors: tuple[str, ...]
    quote: Quote | None
    bars_ok: bool
    bars_note: str
    book_ok: bool
    side: Side
    stop: Decimal
    target: Decimal | None
    expires_ts: int
    equity: Decimal
    day_start_equity: Decimal
    week_start_equity: Decimal
    open_risk: Decimal
    open_trades: int
    peak_equity: Decimal
    related_risk: Decimal
    """What open trades in linked markets still risk, whichever way they go."""
    related_trade: str
    """The name of a related market that already has a trade the same way, or nothing."""
    events: tuple[tuple[int, str], ...]
    calendar_read: bool = False
    """The app itself read this week's economic calendar not long ago. Its big US news is part of `events`."""


@dataclass(frozen=True, slots=True)
class Check:
    order: int
    code: str
    name: str
    passed: bool
    message: str


@dataclass(frozen=True, slots=True)
class GateResult:
    verdict: Verdict
    primary: Check | None
    checks: tuple[Check, ...]
    size: SizeResult | None
    entry: Decimal | None


Outcome = tuple[bool, str]


def expected_entry(q: Quote, side: Side, inst: Instrument) -> Decimal:
    return q.ask + inst.costs.slippage if side is Side.LONG else q.bid - inst.costs.slippage


def _need_quote(g: GateInput) -> Quote:
    if g.quote is None:
        raise ValueError("no price")
    return g.quote


def _size(g: GateInput) -> SizeResult:
    entry = expected_entry(_need_quote(g), g.side, g.inst)
    return size_position(g.equity, g.settings.risk_per_trade_pct, g.settings.max_leverage, entry, g.stop, g.inst)


def _system(g: GateInput) -> Outcome:
    return not g.system_errors, "; ".join(g.system_errors) or "The app is running normally."


def _kill(g: GateInput) -> Outcome:
    on = g.settings.kill_switch
    return (
        not on,
        "You pressed the stop switch. Turn it off to continue." if on else "The stop switch is off.",
    )


def _allowed(g: GateInput) -> Outcome:
    if g.inst.is_crypto and not g.settings.crypto_paper_trading:
        return False, "Bitcoin and Ether are view-only until you turn on crypto paper trading in Settings."
    return True, "Paper trading is on for this instrument."


def _fresh(g: GateInput) -> Outcome:
    if g.quote is None:
        return False, "There is no live price."
    age = g.now - g.quote.ts
    if age > MAX_QUOTE_AGE_MS:
        return False, f"The last price is {age // 1000} seconds old."
    if age < -5_000:
        return False, "The price is dated in the future. Check your computer's clock."
    return True, "The price is live."


def _quality(g: GateInput) -> Outcome:
    if not g.bars_ok:
        return False, g.bars_note or "The candle data has a problem."
    if "book" in g.inst.capabilities and not g.book_ok:
        return False, "The order book is out of sync and is being reloaded."
    q = _need_quote(g)
    if not (0 < q.bid <= q.ask):
        return False, "The buy and sell prices do not make sense."
    return True, "The data passed its checks."


def _hours(g: GateInput) -> Outcome:
    if g.inst.is_gold and not g.inst.simulated and not gold_market_open(g.now):
        return False, "The main gold market is closed, so prices are unreliable."
    return True, "The market is open."


def _news_checked(g: GateInput) -> Outcome:
    if g.calendar_read and not g.inst.simulated:
        return True, "The app read this week's economic calendar."
    if g.inst.simulated or g.settings.news_checked_day == utc_day(g.now):
        return (
            True,
            "You checked today's news calendar." if not g.inst.simulated else "Not needed for practice data.",
        )
    return False, "The app could not read the economic calendar. Look at one yourself, then confirm it on the News screen."


def _news_window(g: GateInput) -> Outcome:
    span = g.settings.news_block_minutes * 60_000
    near = [name for ts, name in g.events if abs(ts - g.now) <= span]
    if near and not g.inst.simulated:
        return False, f"Too close to news: {near[0]}."
    return True, "No listed news nearby."


def _expiry(g: GateInput) -> Outcome:
    live = g.now < g.expires_ts
    return live, "The setup is still current." if live else "This setup has expired."


def _levels(g: GateInput) -> Outcome:
    entry = expected_entry(_need_quote(g), g.side, g.inst)
    levels = [g.stop] if g.target is None else [g.stop, g.target]
    if not all(x.is_finite() and x > 0 for x in levels):
        return False, "The stop or the target is not a real price."
    ahead = levels[1:] if g.side is Side.LONG else levels[:1]
    behind = levels[:1] if g.side is Side.LONG else levels[1:]
    if not (all(x < entry for x in behind) and all(x > entry for x in ahead)):
        return False, "Price has already passed the stop or the target."
    if g.target is None:
        return True, "The stop is on the right side of the price. It moves along with the trade, so there is no target."
    return True, "The stop and target are on the right sides of the price."


def _cost(g: GateInput) -> Outcome:
    entry = expected_entry(_need_quote(g), g.side, g.inst)
    c = g.inst.costs
    paid = _need_quote(g).spread + 2 * c.slippage + (entry + g.stop) * c.fee_bps / 10_000
    share = paid / abs(entry - g.stop) * 100
    limit = g.settings.max_cost_share_pct
    text = f"Costs are {share:.0f}% of the distance to the stop (limit {limit:.0f}%)."
    return share <= limit, text


LEAST_GAIN = Decimal("0.2")
"""What a won trade must bring for each 1 at risk. At this number five of six trades must win just to lose nothing."""


def _worth(g: GateInput) -> Outcome:
    if g.target is None:
        return True, "There is no fixed target. The trade runs as long as price does."
    entry = expected_entry(_need_quote(g), g.side, g.inst)
    gain = abs(g.target - entry) - cost_per_unit(entry, g.target, g.inst)
    loss = abs(entry - g.stop) + cost_per_unit(entry, g.stop, g.inst)
    if gain <= 0:
        return False, "The target is so near that costs would take the whole win."
    each = gain / loss
    return each >= LEAST_GAIN, f"A win brings {each:.2f} for each 1 at risk, after costs (at least {LEAST_GAIN})."


SIZE_TEXT = {
    "MIN_LOT_EXCEEDS_RISK": "Even the smallest size would risk more than your limit.",
    "MIN_LOT_EXCEEDS_LEVERAGE": "Even the smallest size would go over your leverage limit.",
    "NO_EQUITY": "The paper account is empty. Add practice money on the Paper trading screen.",
}


def _sizing(g: GateInput) -> Outcome:
    r = _size(g)
    if not r.ok:
        return False, SIZE_TEXT.get(r.reason or "", "The size could not be worked out.")
    return True, f"Size {r.volume.normalize():f} {g.inst.volume_name}."


def _trade_risk(g: GateInput) -> Outcome:
    r = _size(g)
    ok = r.ok and r.loss_at_stop <= r.risk_budget
    return ok, f"Planned loss {r.loss_at_stop:.2f} against a limit of {r.risk_budget:.2f}."


def _daily(g: GateInput) -> Outcome:
    lost = g.day_start_equity - g.equity
    limit = g.day_start_equity * g.settings.max_daily_loss_pct / 100
    if g.day_start_equity <= 0:
        return False, "The paper account is empty."
    if lost >= limit:
        return False, f"Today's loss of {lost:.2f} reached your daily limit of {limit:.2f}."
    return True, f"Today's result is {-lost:+.2f}. The daily loss limit is {limit:.2f}."


def _weekly(g: GateInput) -> Outcome:
    lost = g.week_start_equity - g.equity
    limit = g.week_start_equity * g.settings.max_weekly_loss_pct / 100
    if g.week_start_equity <= 0:
        return False, "The paper account is empty."
    if lost >= limit:
        return False, f"The last seven days lost {lost:.2f} and reached your weekly limit of {limit:.2f}. Take a break."
    return True, f"The result of the last seven days is {-lost:+.2f}. The weekly loss limit is {limit:.2f}."


def _open_risk(g: GateInput) -> Outcome:
    if not g.open_risk.is_finite() or g.open_risk < 0:
        return False, "The risk of your open trades could not be worked out."
    limit = g.equity * g.settings.max_open_risk_pct / 100
    total = g.open_risk + _size(g).loss_at_stop
    return total <= limit, f"Total open risk would be {total:.2f} against a limit of {limit:.2f}."


def _group_risk(g: GateInput) -> Outcome:
    if not g.related_risk.is_finite() or g.related_risk < 0:
        return False, "The risk in linked markets could not be worked out."
    limit = g.equity * g.settings.max_group_risk_pct / 100
    total = g.related_risk + _size(g).loss_at_stop
    return total <= limit, f"Risk in markets that move together would be {total:.2f} against a limit of {limit:.2f}."


def _count(g: GateInput) -> Outcome:
    ok = g.open_trades < g.settings.max_open_trades
    return ok, f"{g.open_trades} of {g.settings.max_open_trades} trades are open."


def _drawdown(g: GateInput) -> Outcome:
    if not g.peak_equity.is_finite() or g.peak_equity <= 0:
        return False, "The paper account is empty."
    fall = max(ZERO, (g.peak_equity - g.equity) / g.peak_equity * 100)
    limit = g.settings.max_drawdown_pct
    if fall >= limit:
        return (
            False,
            f"The account is {fall:.1f}% below its best. Look at it in Settings before you go on.",
        )
    return True, f"The account is {fall:.1f}% below its best. Trading stops at {limit:.0f}%."


def _related(g: GateInput) -> Outcome:
    if g.settings.one_per_group and g.related_trade:
        return False, f"{g.related_trade} already has a trade in this direction, and the two move together."
    return True, "No related market has a trade in this direction."


CHECKS: tuple[tuple[int, str, str, Callable[[GateInput], Outcome]], ...] = (
    (10, "SYSTEM_HEALTH", "App health", _system),
    (20, "KILL_SWITCH", "Stop switch", _kill),
    (30, "INSTRUMENT_ALLOWED", "Instrument allowed", _allowed),
    (40, "DATA_FRESH", "Live price", _fresh),
    (50, "DATA_QUALITY", "Data quality", _quality),
    (60, "MARKET_HOURS", "Market open", _hours),
    (70, "NEWS_CHECKED", "News checked today", _news_checked),
    (80, "NEWS_WINDOW", "Away from news", _news_window),
    (90, "SETUP_CURRENT", "Setup still current", _expiry),
    (100, "LEVELS_VALID", "Stop and target", _levels),
    (110, "COST_SHARE", "Trading costs", _cost),
    (115, "TARGET_WORTH", "Worth the risk", _worth),
    (120, "POSITION_SIZE", "Position size", _sizing),
    (130, "TRADE_RISK", "Risk on this trade", _trade_risk),
    (140, "DAILY_LOSS", "Daily loss limit", _daily),
    (142, "WEEKLY_LOSS", "Weekly loss limit", _weekly),
    (145, "DRAWDOWN", "Fall from the best", _drawdown),
    (150, "OPEN_RISK", "Total open risk", _open_risk),
    (155, "GROUP_RISK", "Linked markets together", _group_risk),
    (160, "OPEN_TRADES", "Number of trades", _count),
    (170, "RELATED_MARKET", "Related markets", _related),
)


def evaluate(g: GateInput) -> GateResult:
    results = []
    for order, code, name, fn in CHECKS:
        try:
            passed, message = fn(g)
            results.append(Check(order, code, name, passed is True, message))
        except Exception as error:
            if g.quote is not None:
                log.exception("gate check %s failed", code)
            text = (
                "Cannot check without a live price."
                if g.quote is None
                else f"This check failed to run ({type(error).__name__})."
            )
            results.append(Check(order, code if g.quote is None else "SYSTEM_ERROR", name, False, text))
    primary = next((c for c in results if not c.passed), None)
    size = entry = None
    if g.quote is not None:
        try:
            entry = expected_entry(g.quote, g.side, g.inst)
            size = _size(g)
        except Exception:
            log.exception("gate sizing failed")
            primary = primary or Check(0, "SYSTEM_ERROR", "Position size", False, "The size could not be worked out.")
    if primary is None and size is not None and size.ok:
        return GateResult(Verdict.ELIGIBLE, None, tuple(results), size, entry)
    return GateResult(Verdict.BLOCKED, primary, tuple(results), size, entry)
