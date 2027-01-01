"""Exact values and edges in the money code, worked out by hand. Written after changing the code on purpose
showed which small mistakes the other tests did not notice."""

import hashlib
import json
from dataclasses import replace
from decimal import Decimal as D

import pytest

from marketmind.book.sync import BookState, OrderBook, WallTracker
from marketmind.core.instruments import INSTRUMENTS
from marketmind.core.types import Bar, Quote, Setup, Side, Verdict
from marketmind.engine.store import connect
from marketmind.ledger.ledger import MAX_AMOUNT, Kind, LedgerBook, LedgerError, LedgerName
from marketmind.paper import broker, fills
from marketmind.paper.broker import PaperBroker, PaperTrade, check_bars, check_quote, costs_so_far, floating
from marketmind.risk import gate as gate_mod
from marketmind.risk.gate import CHECKS, evaluate
from marketmind.risk.sizing import size_position
from tests.test_money import FAILURES, GOLD, PERP, WED, S, good_input

DEMO = INSTRUMENTS["DEMO-GOLD"]
HOUR = 3_600_000
MINUTE = 60_000

GOOD_MESSAGES = {
    "SYSTEM_HEALTH": "The app is running normally.",
    "KILL_SWITCH": "The stop switch is off.",
    "INSTRUMENT_ALLOWED": "Paper trading is on for this instrument.",
    "DATA_FRESH": "The price is live.",
    "DATA_QUALITY": "The data passed its checks.",
    "MARKET_HOURS": "The market is open.",
    "NEWS_CHECKED": "You checked today's news calendar.",
    "NEWS_WINDOW": "No listed news nearby.",
    "SETUP_CURRENT": "The setup is still current.",
    "LEVELS_VALID": "The stop and target are on the right sides of the price.",
    # 0.1 spread + 0.2 slippage + (3000.2 + 2970) * 0.0005 fees = 3.2851, over 30.2 to the stop.
    "COST_SHARE": "Costs are 11% of the distance to the stop (limit 25%).",
    # Win: 59.8 less 0.1 slippage and (3000.2 + 3060.1) * 0.0005 fees. Loss: 30.2 plus 0.1 and (3000.2 + 2970.1) * 0.0005.
    "TARGET_WORTH": "A win brings 1.70 for each 1 at risk, after costs (at least 0.2).",
    "POSITION_SIZE": "Size 1502 contracts.",
    "TRADE_RISK": "Planned loss 49.99 against a limit of 50.00.",
    "DAILY_LOSS": "Today's result is +0.00. The daily loss limit is 200.00.",
    "WEEKLY_LOSS": "The result of the last seven days is +0.00. The weekly loss limit is 500.00.",
    "OPEN_RISK": "Total open risk would be 49.99 against a limit of 200.00.",
    "GROUP_RISK": "Risk in markets that move together would be 49.99 against a limit of 100.00.",
    "OPEN_TRADES": "0 of 3 trades are open.",
    "DRAWDOWN": "The account is 0.0% below its best. Trading stops at 10%.",
    "RELATED_MARKET": "No related market has a trade in this direction.",
}
BAD_MESSAGES = [
    "disk full",
    "You pressed the stop switch. Turn it off to continue.",
    "Bitcoin and Ether are view-only until you turn on crypto paper trading in Settings.",
    "The last price is 15 seconds old.",
    "The price is dated in the future. Check your computer's clock.",
    "There is no live price.",
    "The candle data has a problem.",
    "The order book is out of sync and is being reloaded.",
    "The buy and sell prices do not make sense.",
    "The last price is 259200 seconds old.",
    "The app could not read the economic calendar. Look at one yourself, then confirm it on the News screen.",
    "Too close to news: CPI.",
    "This setup has expired.",
    "Price has already passed the stop or the target.",
    "Price has already passed the stop or the target.",
    "Costs are 63% of the distance to the stop (limit 25%).",
    "A win brings 0.17 for each 1 at risk, after costs (at least 0.2).",
    "Even the smallest size would risk more than your limit.",
    "Today's loss of 200.00 reached your daily limit of 200.00.",
    "The last seven days lost 500.00 and reached your weekly limit of 500.00. Take a break.",
    "Total open risk would be 239.99 against a limit of 200.00.",
    "3 of 3 trades are open.",
    "The account is 10.0% below its best. Look at it in Settings before you go on.",
    "Ether perpetual already has a trade in this direction, and the two move together.",
]


def failed(**change) -> set[str]:
    return {c.code for c in evaluate(good_input(**change)).checks if not c.passed}


def message(code: str, **change) -> str:
    return next(c.message for c in evaluate(good_input(**change)).checks if c.code == code)


def test_the_words_the_owner_reads_when_all_is_well():
    assert {c.code: c.message for c in evaluate(good_input()).checks} == GOOD_MESSAGES


@pytest.mark.parametrize("case,text", list(zip(FAILURES, BAD_MESSAGES, strict=True)))
def test_the_words_the_owner_reads_when_blocked(case, text):
    change, _ = case
    primary = evaluate(good_input(**change)).primary
    assert primary and primary.message == text


def test_other_messages():
    assert message("SYSTEM_HEALTH", system_errors=("a", "b")) == "a; b"
    assert message("DATA_QUALITY", bars_ok=False, bars_note="Two candles are missing.") == "Two candles are missing."
    assert message("NEWS_CHECKED", inst=DEMO) == "Not needed for practice data."
    assert message("DAILY_LOSS", equity=D(0), day_start_equity=D(0)) == "The paper account is empty."
    assert message("WEEKLY_LOSS", equity=D(0), week_start_equity=D(0)) == "The paper account is empty."
    week = message("WEEKLY_LOSS", equity=D(10_120), week_start_equity=D(10_000))
    assert week == "The result of the last seven days is +120.00. The weekly loss limit is 500.00."
    assert message("POSITION_SIZE", equity=D(0)).startswith("The paper account is empty. Add practice money")
    assert message("POSITION_SIZE", stop=D("3000.2")) == "The size could not be worked out."
    assert message("OPEN_RISK", open_risk=D(-1)) == "The risk of your open trades could not be worked out."
    tight = S.model_copy(update={"max_leverage": D(1)})
    r = evaluate(good_input(settings=tight, equity=D(2), day_start_equity=D(2), stop=D("2999.9")))
    assert next(c.message for c in r.checks if c.code == "POSITION_SIZE") == (
        "Even the smallest size would go over your leverage limit."
    )
    no_price = {c.code: c.message for c in evaluate(good_input(quote=None)).checks}
    assert no_price["COST_SHARE"] == "Cannot check without a live price."


def test_fall_from_the_best_edges():
    assert "DRAWDOWN" not in failed(peak_equity=D("11111.1")) and "DRAWDOWN" in failed(peak_equity=D("11111.2"))
    assert message("DRAWDOWN", peak_equity=D(9_000)) == "The account is 0.0% below its best. Trading stops at 10%."
    for odd in (D(0), D(-1), D("NaN"), D("Infinity")):
        assert message("DRAWDOWN", peak_equity=odd) == "The paper account is empty."
    wide = S.model_copy(update={"max_drawdown_pct": D(20), "one_per_group": False})
    assert failed(settings=wide, peak_equity=D(12_000), related_trade="Ether perpetual") == set()


def test_weekend_message():
    sat = WED + 3 * 24 * HOUR
    assert message("MARKET_HOURS", now=sat) == "The main gold market is closed, so prices are unreliable."
    assert "MARKET_HOURS" not in failed(now=sat, inst=DEMO)


def test_price_age_edges():
    def at(age):
        return failed(quote=Quote(D(3000), D("3000.1"), WED - age))

    assert at(15_000) == set() and at(-5_000) == set()
    assert "DATA_FRESH" in at(15_001) and "DATA_FRESH" in at(-5_001)


def test_quote_sanity_edges():
    assert "DATA_QUALITY" not in failed(quote=Quote(D(3000), D(3000), WED))
    assert "DATA_QUALITY" not in failed(quote=Quote(D("0.5"), D("0.6"), WED))
    assert "DATA_QUALITY" in failed(quote=Quote(D(0), D(3000), WED))


def test_news_window_edges():
    for minutes, blocked in ((30, True), (-30, True)):
        ts = WED + minutes * MINUTE
        assert ("NEWS_WINDOW" in failed(events=((ts, "CPI"),))) is blocked
        beyond = ts + (1 if minutes > 0 else -1)
        assert "NEWS_WINDOW" not in failed(events=((beyond, "CPI"),))
    assert "NEWS_WINDOW" not in failed(events=((WED, "CPI"),), inst=DEMO)


def test_level_edges():
    # A long would open at 3000.2 and a short at 2999.9.
    for change in ({"stop": D("3000.2")}, {"target": D("3000.2")}, {"stop": D(0)}, {"stop": D(-1)}):
        assert "LEVELS_VALID" in failed(**change), change
    short = {"side": Side.SHORT, "stop": D(3030), "target": D(2940)}
    assert failed(**short) == set()
    for change in ({"stop": D("2999.9")}, {"target": D("2999.9")}, {"target": D(0)}, {"target": D(-1)}):
        assert "LEVELS_VALID" in failed(**(short | change)), change
    cheap = {"quote": Quote(D("1.5"), D("1.6"), WED), "stop": D("0.5"), "target": D(9)}
    assert "LEVELS_VALID" not in failed(**cheap)
    cheap_short = {"side": Side.SHORT, "quote": Quote(D("1.5"), D("1.6"), WED), "stop": D(9), "target": D("0.5")}
    assert "LEVELS_VALID" not in failed(**cheap_short)


def test_a_target_must_be_worth_its_risk():
    # The broker's gold has no fees: 10 to the stop and 0.05 slippage lose 10.05. A fifth is 2.01, so 2.06 to the target.
    gold = {"inst": GOLD, "quote": Quote(D(3000), D("3000.35"), WED), "stop": D("2990.40")}
    assert "TARGET_WORTH" not in failed(**gold, target=D("3002.46"))
    assert "TARGET_WORTH" in failed(**gold, target=D("3002.45"))
    short = gold | {"side": Side.SHORT, "stop": D("3009.95")}
    assert "TARGET_WORTH" not in failed(**short, target=D("2997.89"))
    assert "TARGET_WORTH" in failed(**short, target=D("2997.90"))
    near = message("TARGET_WORTH", **gold, target=D("3000.45"))
    assert near == "The target is so near that costs would take the whole win."
    assert message("TARGET_WORTH", target=None).startswith("There is no fixed target")
    assert "TARGET_WORTH" not in failed(target=None)


def test_cost_limit_is_exact():
    # No fees on the broker's gold: 0.35 spread + 2 * 0.05 slippage = 0.45. A quarter of 1.80 is exactly the limit.
    gold = {"inst": GOLD, "quote": Quote(D(3000), D("3000.35"), WED)}
    entry = D("3000.40")
    assert "COST_SHARE" not in failed(**gold, stop=entry - D("1.80"))
    assert "COST_SHARE" in failed(**gold, stop=entry - D("1.79"))
    short = gold | {"side": Side.SHORT, "target": D(2900)}
    assert "COST_SHARE" not in failed(**short, stop=D("2999.95") + D("1.80"))
    assert "COST_SHARE" in failed(**short, stop=D("2999.95") + D("1.79"))
    # With fees, at a price where one part in ten thousand decides it.
    assert message("COST_SHARE", stop=D(2985)) == "Costs are 22% of the distance to the stop (limit 25%)."


def test_daily_loss_edge():
    assert "DAILY_LOSS" not in failed(equity=D("9800.01"))
    assert "DAILY_LOSS" in failed(equity=D(9800))
    assert "DAILY_LOSS" not in failed(day_start_equity=D(1), equity=D(1))
    three = S.model_copy(update={"max_daily_loss_pct": D(3)})
    assert "DAILY_LOSS" not in failed(settings=three, equity=D("9700.01"))
    assert "DAILY_LOSS" in failed(settings=three, equity=D(9700))


def test_open_risk_edge():
    mine = evaluate(good_input()).size.loss_at_stop
    assert "OPEN_RISK" not in failed(open_risk=D(200) - mine)
    assert "OPEN_RISK" in failed(open_risk=D(200) - mine + D("0.0000001"))
    three = S.model_copy(update={"max_open_risk_pct": D(3)})
    assert "OPEN_RISK" not in failed(settings=three, open_risk=D(300) - mine)
    assert "OPEN_RISK" in failed(settings=three, open_risk=D(301) - mine)


def test_a_size_that_failed_never_counts_as_safe():
    assert {"POSITION_SIZE", "TRADE_RISK"} <= failed(equity=D(0))


def test_every_field_of_a_size():
    # 0.09 lots of 100 oz. Slippage 0.05 on 9 oz = 0.45.
    r = size_position(D(10_000), D(1), D(30), D(3000), D(2990), GOLD)
    assert (r.volume, r.risk_budget, r.loss_at_stop, r.cost_at_stop, r.notional) == (
        D("0.09"), D(100), D("90.45"), D("0.45"), D(27_000),
    )  # fmt: skip
    # 3818 contracts of 0.001 oz. Cost per oz 0.1 + 5990.1 * 0.0005 = 3.09505.
    p = size_position(D(10_000), D("0.5"), D(30), D(3000), D(2990), PERP)
    assert p.cost_at_stop == D("3.818") * D("3.09505")
    assert p.loss_at_stop == D("3.818") * D("13.09505")


def test_size_limits_that_are_not_risk():
    # Leverage 1 on 10,000 at 3000 an ounce: 3.33 oz, so 0.03 lots.
    r = size_position(D(10_000), D(1), D(1), D(3000), D(2999), GOLD)
    assert r.volume == D("0.03")
    # The venue's largest size.
    big = size_position(D(10**9), D(2), D(30), D(3000), D(2990), GOLD)
    assert big.volume == GOLD.max_volume
    # Exactly the smallest size is allowed. 10.05 an ounce on one ounce.
    assert size_position(D("1005"), D(1), D(30), D(3000), D(2990), GOLD).volume == D("0.01")
    small = size_position(D("1004.99"), D(1), D(30), D(3000), D(2990), GOLD)
    assert (small.volume, small.reason, small.risk_budget) == (0, "MIN_LOT_EXCEEDS_RISK", D("10.0499"))
    assert (small.loss_at_stop, small.cost_at_stop, small.notional) == (0, 0, 0)
    lev = size_position(D(2000), D(2), D(1), D(3000), D(2999), GOLD)
    assert (lev.reason, lev.risk_budget) == ("MIN_LOT_EXCEEDS_LEVERAGE", D(40))


def test_a_tie_between_risk_and_leverage_names_risk():
    # 0.5 an ounce of loss against 1% is the same size as a price of 50 against 1x.
    free = replace(GOLD, costs=replace(GOLD.costs, slippage=D(0)))
    r = size_position(D(10), D(1), D(1), D(50), D("49.5"), free)
    assert r.reason == "MIN_LOT_EXCEEDS_RISK"


@pytest.mark.parametrize("field", range(5))
@pytest.mark.parametrize("bad", ["NaN", "Infinity", "0", "-1"])
def test_every_input_is_checked(field, bad):
    values = [D(10_000), D(1), D(30), D(3000), D(2990)]
    values[field] = D(bad)
    r = size_position(*values, GOLD)
    expected = "NO_EQUITY" if field == 0 and bad in ("0", "-1") else "INVALID_INPUT"
    assert (r.reason, r.volume, r.risk_budget, r.notional) == (expected, 0, 0, 0)


def test_small_but_valid_inputs_are_accepted():
    r = size_position(D("0.9"), D("0.5"), D("0.5"), D("0.8"), D("0.7"), replace(GOLD, contract_size=D("0.001")))
    assert r.reason is None


# Two ounces of the OKX gold contract, held for one and a half funding periods.
LONG = PaperTrade(
    7, LedgerName.PAPER, "XAU-PERP", "own", "15m", Side.LONG, D(2000), D(2), D("3000.2"), D(2970), D(3060),
    D(66), WED, WED, WED + 24 * HOUR,
)  # fmt: skip
SHORT = replace(LONG, side=Side.SHORT, stop=D(3030), target=D(2940))
LATER = WED + 12 * HOUR


def test_costs_and_floating_profit():
    # Fees 3.0002 in and 3.01 out, holding 3000.2 * 2 * 0.0001 * 1.5 = 0.90006.
    assert costs_so_far(LONG, D(3010), LATER, PERP) == D("6.91026")
    assert costs_so_far(LONG, D(3010), WED - 5, PERP) == D("6.0102")
    q = Quote(D("3010.1"), D("3010.3"), LATER)
    assert floating(LONG, q, LATER, PERP) == D("19.6") - D("6.91026")
    # The short buys back at 3010.3 + 0.1: fees 3.0002 + 3.0104.
    assert floating(SHORT, q, LATER, PERP) == D("-20.4") - D("6.91066")


@pytest.fixture
def desk(tmp_path):
    db = connect(tmp_path / "t.db")
    return PaperBroker(db, LedgerBook(db))


def open_one(desk: PaperBroker, **change) -> int:
    setup = Setup("s1", "XAU-PERP", "15m", "own", Side.LONG, WED, WED + 1000, 3000.1, 2970.0, 3060.0, "my reason")
    return desk.open(setup, evaluate(good_input(**change)), PERP, WED, HOUR, {"a": 1})


def test_an_opened_trade_keeps_every_detail(desk):
    size = evaluate(good_input()).size
    tid = open_one(desk)
    [t] = desk.open_trades()
    assert t == PaperTrade(
        tid, LedgerName.PAPER, "XAU-PERP", "own", "15m", Side.LONG, D(1502), D("1.502"), D("3000.2"), D(2970), D(3060),
        size.loss_at_stop, WED, WED, WED + HOUR, 0.0, D("3000.1"), WED, open_risk=size.loss_at_stop,
    )  # fmt: skip
    row = desk.db.execute("SELECT status, reason, evidence FROM trades").fetchone()
    assert (row["status"], row["reason"], json.loads(row["evidence"])) == ("OPEN", "my reason", {"a": 1})
    assert desk.open_trades(LedgerName.PRACTICE) == [] and desk.open_trades(LedgerName.PAPER) == [t]


def test_only_a_passed_gate_can_open(desk):
    good = evaluate(good_input())
    setup = Setup("s1", "XAU-PERP", "15m", "own", Side.LONG, WED, WED, 3000.1, 2970.0, 3060.0, "")
    blocked = evaluate(good_input(open_trades=3))
    assert blocked.verdict is Verdict.BLOCKED
    refused = replace(good.size, reason="X")
    for bad in (blocked, replace(good, size=None), replace(good, entry=None), replace(good, size=refused)):
        with pytest.raises(ValueError, match=r"^The safety gate did not allow this trade\.$"):
            desk.open(setup, bad, PERP, WED, HOUR, {})
    assert desk.open_trades() == []


def test_closing_books_profit_and_costs(desk):
    tid = open_one(desk)
    t = replace(desk.open_trades()[0], units=D(2))
    # 19.60 gross. Costs of 6.91026 round up to 6.92.
    assert desk.close(t, D(3010), "TARGET", LATER, PERP) == D("12.68")
    row = desk.db.execute("SELECT * FROM trades").fetchone()
    got = (row["status"], row["exit"], row["closed_ts"], row["exit_reason"], row["gross"], row["costs"], row["checked_ts"])
    assert got == ("CLOSED", "3010", LATER, "TARGET", "19.60", "6.92", LATER)
    booked = [(e.kind, e.amount, e.ts, e.note, e.meta) for e in desk.book.entries(LedgerName.PAPER)]
    assert booked == [
        (Kind.TRADE_PNL, D("19.60"), LATER, f"Trade {tid} target", {"trade": tid}),
        (Kind.FEE, D("-6.92"), LATER, f"Trade {tid} costs", {"trade": tid}),
    ]
    with pytest.raises(ValueError, match=r"^That trade is already closed\.$"):
        desk.close(t, D(3010), "TARGET", LATER, PERP)


def test_a_trade_without_costs_books_no_fee(desk):
    open_one(desk)
    free = replace(PERP, costs=replace(PERP.costs, fee_bps=D(0), holding_bps_per_8h=D(0)))
    desk.close(desk.open_trades()[0], D(3010), "OWNER", LATER, free)
    assert [e.kind for e in desk.book.entries(LedgerName.PAPER)] == [Kind.TRADE_PNL]


def test_a_live_price_is_judged_on_the_side_you_would_trade():
    # A long sells at the bid, a short buys at the ask.
    assert check_quote(LONG, Quote(D(2970), D(2990), WED), PERP) == (D("2969.9"), "STOP")
    assert check_quote(LONG, Quote(D("2970.1"), D("2970.2"), WED), PERP) is None
    assert check_quote(LONG, Quote(D(3059), D(3061), WED), PERP) is None
    assert check_quote(SHORT, Quote(D(3010), D(3030), WED), PERP) == (D("3030.1"), "STOP")
    assert check_quote(SHORT, Quote(D(2939), D(2941), WED), PERP) is None


def bar(minute: int, o=3000.0, h=3001.0, low=2999.0, c=3000.0, closed=True) -> Bar:
    return Bar(WED + minute * MINUTE, o, h, low, c, 1.0, closed=closed)


def test_replaying_missed_candles():
    hit = {"low": 2960.0}
    done = (D("2969.9"), "STOP")
    assert check_bars(LONG, [bar(0), bar(1, **hit)], MINUTE, PERP) == (*done, WED + 2 * MINUTE)
    # A candle still forming is not used, and neither is one from before the trade.
    assert check_bars(LONG, [bar(0, **hit, closed=False)], MINUTE, PERP) is None
    assert check_bars(LONG, [bar(-1, **hit)], MINUTE, PERP) is None
    # The minute the trade was opened in: a stop counts, a target does not, and a long candle settles nothing.
    opened_mid = replace(LONG, opened_ts=WED + 1, checked_ts=WED + 1)
    assert check_bars(opened_mid, [bar(0, **hit)], MINUTE, PERP) == (*done, WED + MINUTE)
    assert check_bars(opened_mid, [bar(0, h=3100.0)], MINUTE, PERP) is None
    assert check_bars(opened_mid, [bar(0, **hit)], 5 * MINUTE, PERP) == (*done, WED + 5 * MINUTE)
    assert check_bars(opened_mid, [bar(0, **hit)], 15 * MINUTE, PERP) is None
    # Candles that were already checked are not used again. A part-checked one is.
    seen = replace(LONG, checked_ts=WED + 2 * MINUTE)
    assert check_bars(seen, [bar(1, **hit)], MINUTE, PERP) is None
    assert check_bars(seen, [bar(2, **hit)], MINUTE, PERP) == (*done, WED + 3 * MINUTE)
    part = replace(LONG, checked_ts=WED + 90_000)
    assert check_bars(part, [bar(1, **hit)], MINUTE, PERP) == (*done, WED + 2 * MINUTE)


def test_replay_pays_half_the_spread():
    # Half of the assumed 0.1 spread: the stop at 2970 is reached when the mid price touches 2970.05.
    assert check_bars(LONG, [bar(0, low=2970.05)], MINUTE, PERP) == (D("2969.9"), "STOP", WED + MINUTE)
    assert check_bars(LONG, [bar(0, low=2970.06)], MINUTE, PERP) is None


def test_time_limit_edge():
    t = replace(LONG, expires_ts=WED + 2 * MINUTE)
    assert check_bars(t, [bar(0)], MINUTE, PERP) is None
    # 3000 less half the spread (0.05) and slippage (0.1).
    assert check_bars(t, [bar(0), bar(1)], MINUTE, PERP) == (D("2999.85"), "TIME", WED + 2 * MINUTE)
    short = replace(SHORT, expires_ts=WED + 2 * MINUTE)
    assert check_bars(short, [bar(1)], MINUTE, PERP) == (D("3000.15"), "TIME", WED + 2 * MINUTE)


def test_ledger_and_instrument_of_a_trade():
    assert broker.ledger_for(DEMO) is LedgerName.PRACTICE and broker.ledger_for(PERP) is LedgerName.PAPER


@pytest.fixture
def book(tmp_path):
    return LedgerBook(connect(tmp_path / "l.db"))


REFUSED = [
    (LedgerName.PAPER, Kind.BUY, 1, "BUY entries do not belong in the PAPER ledger."),
    (LedgerName.PAPER, Kind.DEPOSIT, "NaN", "That amount is not a usable number."),
    (LedgerName.PAPER, Kind.DEPOSIT, 0, "A deposit must be more than zero."),
    (LedgerName.PAPER, Kind.WITHDRAWAL, 0, "This entry must reduce the balance."),
    (LedgerName.PAPER, Kind.FEE, 0, "This entry must reduce the balance."),
    (LedgerName.PAPER, Kind.WITHDRAWAL, "-0.01", "There is not enough money in this account."),
]


@pytest.mark.parametrize("name,kind,amount,text", REFUSED)
def test_refused_entries_say_why(book, name, kind, amount, text):
    with pytest.raises(LedgerError) as error:
        book.post(name, kind, D(amount), 1)
    assert str(error.value) == text
    assert book.entries(name) == []


def test_entries_keep_their_details(book):
    tx = book.post(LedgerName.PAPER, Kind.DEPOSIT, D("10.50"), 5, "first", {"k": "नमस्ते"})
    [e] = book.entries(LedgerName.PAPER)
    assert e == tx
    assert (e.seq, e.note, e.meta, e.reverses, e.prev_hash, len(e.hash)) == (1, "first", {"k": "नमस्ते"}, None, "0" * 64, 64)
    second = book.post(LedgerName.PAPER, Kind.WITHDRAWAL, D("-10.50"), 6)
    assert (second.seq, second.prev_hash, second.note, second.meta) == (2, tx.hash, "", {})
    assert book.balance(LedgerName.PAPER) == 0
    back = book.reverse(second.id, 7, "typo")
    assert (back.kind, back.amount, back.note, back.meta, back.reverses, back.ts) == (
        Kind.REVERSAL, D("10.50"), "typo", {"entry": second.id}, second.id, 7,
    )  # fmt: skip


def test_investment_records_are_exact(book):
    tx = book.invest(Kind.BUY, "BTC", D("0.5"), D("0.8"), D("0.01"), 1, "small")
    assert (tx.amount, tx.note) == (D("-0.41"), "small")
    assert tx.meta == {"asset": "BTC", "quantity": "0.5", "price": "0.8", "fee": "0.01"}
    all_of_it = book.invest(Kind.SELL, "BTC", D("0.5"), D(1), D(0), 2)
    assert all_of_it.amount == D("0.5") and book.holdings() == []
    text = "Quantity and price must be more than zero, and the fee cannot be negative."
    for q, p, f in ((0, 1, 0), (1, 0, 0), (1, 1, -1), ("NaN", 1, 0), (1, "Infinity", 0), (1, 1, "NaN")):
        with pytest.raises(LedgerError) as error:
            book.invest(Kind.BUY, "BTC", D(q), D(p), D(f), 3)
        assert str(error.value) == text
    with pytest.raises(LedgerError, match=r"^Only buys and sells can be recorded here\.$"):
        book.invest(Kind.DEPOSIT, "BTC", D(1), D(1), D(0), 3)
    with pytest.raises(LedgerError, match=r"^You recorded less BTC than this\.$"):
        book.invest(Kind.SELL, "BTC", D(1), D(1), D(0), 3)


def test_reversal_refusals_say_why(book):
    with pytest.raises(LedgerError, match=r"^That entry does not exist\.$"):
        book.reverse(99, 1)
    tx = book.post(LedgerName.PAPER, Kind.DEPOSIT, D(10), 1)
    book.post(LedgerName.PAPER, Kind.WITHDRAWAL, D(-1), 2)
    with pytest.raises(LedgerError, match=r"^Reversing this would make the balance negative\.$"):
        book.reverse(tx.id, 3)
    buy = book.invest(Kind.BUY, "ETH", D(1), D(5), D(0), 4)
    book.invest(Kind.SELL, "ETH", D(1), D(5), D(0), 5)
    with pytest.raises(LedgerError, match=r"^A later sale of ETH depends on this entry\. Reverse that sale first\.$"):
        book.reverse(buy.id, 6)
    with pytest.raises(LedgerError, match=r"^Money cannot move from PAPER to INVESTING\. The ledgers are separate\.$"):
        book.transfer(LedgerName.PAPER, LedgerName.INVESTING, D(1))


def test_a_gap_through_the_stop_with_a_spread():
    # The candle opens at 85 with half a spread of 1: a long sells at 84, a short stopped at 110 buys at 116.
    assert fills.exit_on_range(True, D(90), D(110), D(85), D(88), D(80), D(1), D(2)) == (D(82), "STOP")
    assert fills.exit_on_range(False, D(110), D(90), D(115), D(120), D(112), D(1), D(2)) == (D(118), "STOP")
    # A short is stopped when the high plus half the spread reaches the stop, and wins at exactly its target.
    assert fills.exit_on_range(False, D(110), D(90), D(100), D(109), D(99), D(1), D(0)) == (D(110), "STOP")
    assert fills.exit_on_range(False, D(110), D(90), D(100), D(101), D(89), D(1), D(0)) == (D(90), "TARGET")


def test_ledger_amount_limits(book):
    assert book.post(LedgerName.REAL_RECORD, Kind.DEPOSIT, MAX_AMOUNT, 1).amount == MAX_AMOUNT
    with pytest.raises(LedgerError):
        book.post(LedgerName.REAL_RECORD, Kind.DEPOSIT, MAX_AMOUNT + 1, 1)
    assert book.post(LedgerName.PAPER, Kind.DEPOSIT, D("0.01"), 1).amount == D("0.01")


def test_a_buy_can_be_undone_when_nothing_is_left_short(book):
    first = book.invest(Kind.BUY, "BTC", D("0.5"), D(100), D(0), 1)
    book.invest(Kind.BUY, "BTC", D("0.5"), D(100), D(0), 2)
    book.invest(Kind.BUY, "ETH", D(3), D(100), D(0), 3)
    book.invest(Kind.SELL, "BTC", D("0.5"), D(100), D(0), 4)
    undo = book.reverse(first.id, 5)
    assert [(h.asset, h.quantity) for h in book.holdings()] == [("ETH", D(3))]
    book.reverse(undo.id, 6)
    assert [(h.asset, h.quantity, h.cost) for h in book.holdings()] == [("BTC", D("0.5"), D(50)), ("ETH", D(3), D(300))]
    # A buy that was undone, restored and is needed by a sale cannot simply vanish.
    book.invest(Kind.SELL, "BTC", D("0.5"), D(100), D(0), 7)
    with pytest.raises(LedgerError, match="A later sale of BTC"):
        book.reverse(book.entries(LedgerName.INVESTING)[-2].id, 8)


def test_result_since_a_moment(book):
    book.post(LedgerName.PAPER, Kind.DEPOSIT, D(100), 1)
    book.post(LedgerName.PAPER, Kind.TRADE_PNL, D(7), 9)
    loss = book.post(LedgerName.PAPER, Kind.TRADE_PNL, D(-5), 10)
    book.post(LedgerName.PAPER, Kind.FEE, D(-1), 11)
    assert book.trading_result_since(LedgerName.PAPER, 10) == -6
    assert book.trading_result_since(LedgerName.PAPER, 99) == 0
    undone = book.reverse(loss.id, 12)
    assert book.trading_result_since(LedgerName.PAPER, 10) == -1
    book.reverse(undone.id, 13)
    assert book.trading_result_since(LedgerName.PAPER, 10) == -6
    assert book.balance(LedgerName.PAPER, before_ts=10) == 107 and book.balance(LedgerName.PAPER, before_ts=1) == 0


def test_the_chain_covers_every_part_of_a_record(book):
    """The stored fingerprint must be this exact one, or old records would stop verifying after an update."""
    tx = book.post(LedgerName.PAPER, Kind.DEPOSIT, D(1), 5, "नोट", {"b": 1, "a": "é"})
    body = json.dumps(["PAPER", 1, "DEPOSIT", "1", 5, "नोट", '{"a": "é", "b": 1}', None, "0" * 64], ensure_ascii=False)
    assert tx.hash == hashlib.sha256(body.encode()).hexdigest()
    book.db.execute("DROP TRIGGER ledger_no_update")
    changes = (
        "amount='2'",
        "ts=6",
        "note='x'",
        "meta='{}'",
        "kind='FEE'",
        "reverses=9",
        "prev_hash='1'",
        "hash='1'",
        "seq=2",
    )
    for change in changes:
        book.db.execute("SAVEPOINT s")
        book.db.execute(f"UPDATE ledger SET {change}")
        assert not book.verify(LedgerName.PAPER), change
        book.db.execute("ROLLBACK TO s")
        book.db.execute("RELEASE s")
    assert book.verify(LedgerName.PAPER)


def test_words_when_a_check_or_the_size_breaks(monkeypatch, caplog):
    def boom(*_):
        raise ZeroDivisionError

    broken = [*CHECKS]
    broken[4] = (*broken[4][:3], boom)
    monkeypatch.setattr(gate_mod, "CHECKS", tuple(broken))
    r = evaluate(good_input())
    assert (r.primary.order, r.primary.code, r.primary.name) == (50, "SYSTEM_ERROR", "Data quality")
    assert r.primary.message == "This check failed to run (ZeroDivisionError)."
    assert "gate check DATA_QUALITY failed" in caplog.text
    no_price = evaluate(good_input(quote=None))
    assert (no_price.size, no_price.entry) == (None, None)
    assert {c.code for c in no_price.checks if c.message == "Cannot check without a live price."} >= {"COST_SHARE"}

    monkeypatch.setattr(gate_mod, "CHECKS", tuple(c for c in CHECKS if c[0] < 100))
    monkeypatch.setattr(gate_mod, "size_position", boom)
    r = evaluate(good_input())
    assert r.verdict is Verdict.BLOCKED and r.size is None
    assert (r.primary.order, r.primary.code, r.primary.name, r.primary.passed, r.primary.message) == (
        0, "SYSTEM_ERROR", "Position size", False, "The size could not be worked out.",
    )  # fmt: skip


def test_order_book_details():
    b = OrderBook()
    assert (b.state, b.seq, b.gaps, b.best(), b.top(5), b.imbalance()) == (BookState.EMPTY, -1, 0, None, None, None)
    assert b.snapshot(5, 100, [(10.0, 1.0), (9.0, 3.0), (8.0, 9.0)], [(11.0, 2.0), (12.0, 4.0), (13.0, 9.0)])
    assert (b.seq, b.ts, b.best()) == (5, 100, (10.0, 11.0))
    assert b.top(2) == ([(10.0, 1.0), (9.0, 3.0)], [(11.0, 2.0), (12.0, 4.0)])
    assert b.imbalance(2) == pytest.approx((4 - 6) / 10)
    assert b.update(5, 6, 101, [(9.5, 0.5)], [(11.0, 0.0)])
    assert (b.seq, b.ts, b.best(), b.top(2)[0]) == (6, 101, (10.0, 12.0), [(10.0, 1.0), (9.5, 0.5)])
    assert not b.update(5, 7, 102, [], [])
    assert (b.state, b.gaps, b.bids, b.asks, b.usable) == (BookState.GAP_DETECTED, 1, {}, {}, False)
    b.drop()  # already not in use, so this is not another gap
    assert b.gaps == 1
    assert b.snapshot(8, 103, [(0.5, 1.0)], [(0.6, 1.0)])
    b.drop()
    assert (b.state, b.gaps) == (BookState.GAP_DETECTED, 2)
    # Touching prices are not a real market.
    assert not b.snapshot(9, 104, [(10.0, 1.0)], [(10.0, 1.0)])
    assert (b.state, b.gaps, b.seq, b.ts) == (BookState.INVALID, 3, 9, 104)


def test_imbalance_uses_ten_levels_unless_told():
    b = OrderBook()
    b.snapshot(1, 1, [(100.0 - i, 1.0) for i in range(12)], [(101.0 + i, 1.0 if i < 10 else 50.0) for i in range(12)])
    assert b.imbalance() == 0


def test_wall_edges():
    def book_with(size: float, levels: int = 10) -> OrderBook:
        b = OrderBook()
        asks = [(101.0 + i, 1.0) for i in range(levels)]
        asks[3] = (104.0, size)
        b.snapshot(1, 1, [(100.0 - i, 1.0) for i in range(levels)], asks)
        return b

    w = WallTracker()
    assert w.observe(book_with(8.0), 0) == [] and w.observe(book_with(8.0), 9_999) == []
    assert w.observe(book_with(8.0), 10_000) == [{"side": "ask", "price": 104.0, "size": 8.0, "age_ms": 10_000}]
    assert w.observe(book_with(7.9), 10_001) == [] and w.first_seen == {}
    w.observe(book_with(8.0), 20_000)
    assert w.observe(OrderBook(), 20_001) == [] and w.first_seen == {}
    # Too few levels to say what is normal.
    w.observe(book_with(8.0, levels=9), 0)
    assert w.first_seen == {}
    # The biggest is listed first.
    two = OrderBook()
    bids = [(100.0 - i, 1.0) for i in range(10)]
    bids[2] = (98.0, 30.0)
    asks = [(101.0 + i, 1.0) for i in range(10)]
    asks[2] = (103.0, 60.0)
    two.snapshot(1, 1, bids, asks)
    w.observe(two, 0)
    assert [(x["side"], x["price"]) for x in w.observe(two, 10_000)] == [("ask", 103.0), ("bid", 98.0)]


def test_wall_age_counts_from_when_it_was_first_seen():
    b = OrderBook()
    few_bids = [(100.0 - i, 1.0) for i in range(3)]
    asks = [(101.0 + i, 1.0) for i in range(10)]
    asks[2] = (103.0, 60.0)
    asks[6] = (107.0, 20.0)
    b.snapshot(1, 1, few_bids, asks)
    w = WallTracker()
    assert w.observe(b, 50_000) == [] and w.observe(b, 59_999) == []
    # A thin buy side does not hide the walls on the sell side, and the biggest comes first.
    assert [(x["price"], x["age_ms"]) for x in w.observe(b, 60_001)] == [(103.0, 10_001), (107.0, 10_001)]


def test_small_books_still_have_an_imbalance():
    b = OrderBook()
    b.snapshot(1, 1, [(100.0, 0.3)], [(101.0, 0.1)])
    assert b.imbalance() == pytest.approx(0.5)


def test_a_blocked_setup_still_shows_its_size_and_names():
    r = evaluate(good_input(open_trades=3))
    assert r.verdict is Verdict.BLOCKED and r.entry == D("3000.2") and r.size.volume == D(1502)
    assert [c.name for c in r.checks] == [c[2] for c in CHECKS]


def test_entry_pays_the_spread_and_slippage():
    assert fills.entry_price(True, D(100), D(2), D("0.5")) == D("102.5")
    assert fills.entry_price(False, D(100), D(2), D("0.5")) == D("97.5")
