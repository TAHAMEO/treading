"""Sizing, gate, ledger and fills: the parts where a mistake costs money."""

import sqlite3
from dataclasses import replace
from decimal import Decimal as D

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st
from hypothesis.stateful import RuleBasedStateMachine, invariant, rule

from marketmind.core.instruments import INSTRUMENTS
from marketmind.core.settings import Settings
from marketmind.core.types import Quote, Side, Verdict
from marketmind.ledger.ledger import SCHEMA, Kind, LedgerBook, LedgerError, LedgerName
from marketmind.paper import fills
from marketmind.risk import gate as gate_mod
from marketmind.risk.gate import CHECKS, GateInput, evaluate
from marketmind.risk.sizing import size_position

GOLD = INSTRUMENTS["XAUUSD"]
PERP = INSTRUMENTS["XAU-PERP"]
WED = 1_760_536_800_000  # Wednesday 15 October 2025, 14:00 UTC


def test_hand_worked_size():
    # 10,000 at 1% = 100. Stop 10 away + 0.05 slippage = 10.05 per oz, 1005 per lot. 100/1005 = 0.0995 -> 0.09.
    r = size_position(D(10_000), D(1), D(30), D(3000), D(2990), GOLD)
    assert r.volume == D("0.09")
    assert r.loss_at_stop == D("90.45")
    assert r.notional == D(27_000)


def test_hand_worked_size_with_fees():
    # Fees 5 bp a side: (3000 + 2990 + 0.1) * 0.0005 = 2.99505. Loss per oz 10 + 0.1 + 2.99505.
    r = size_position(D(10_000), D("0.5"), D(30), D(3000), D(2990), PERP)
    assert r.volume == D(3818)
    assert r.loss_at_stop <= D(50)


@given(
    equity=st.decimals(1, 10**7, places=2),
    risk=st.decimals("0.01", 2, places=2),
    lev=st.decimals(1, 30, places=1),
    entry=st.decimals(100, 100_000, places=2),
    gap=st.decimals("0.01", 50, places=2),
    long=st.booleans(),
    name=st.sampled_from(sorted(INSTRUMENTS)),
)
def test_size_never_breaks_a_limit(equity, risk, lev, entry, gap, long, name):
    inst = INSTRUMENTS[name]
    r = size_position(equity, risk, lev, entry, entry - gap if long else entry + gap, inst)
    if r.ok:
        assert r.volume >= inst.min_volume
        assert r.volume % inst.volume_step == 0
        assert r.loss_at_stop <= equity * risk / 100
        assert r.notional <= equity * lev
        bigger = (r.volume + inst.volume_step) / r.volume
        assert r.loss_at_stop * bigger > r.risk_budget or r.notional * bigger > equity * lev or r.volume == inst.max_volume
    else:
        assert r.volume == 0 and r.reason


@pytest.mark.parametrize(
    "equity,entry,stop,reason",
    [
        (100, 3000, 2900, "MIN_LOT_EXCEEDS_RISK"),
        (0, 3000, 2900, "NO_EQUITY"),
        (-5, 3000, 2900, "NO_EQUITY"),
        (100, 3000, 3000, "STOP_EQUALS_ENTRY"),
        ("NaN", 3000, 2900, "INVALID_INPUT"),
        (100, "Infinity", 2900, "INVALID_INPUT"),
        (100, 3000, -1, "INVALID_INPUT"),
    ],
)
def test_size_refusals(equity, entry, stop, reason):
    r = size_position(D(equity), D(1), D(30), D(entry), D(stop), GOLD)
    assert (r.volume, r.reason, r.ok) == (0, reason, False)


def good_input(**changes) -> GateInput:
    base = GateInput(
        now=WED, inst=PERP, settings=Settings(news_checked_day="2025-10-15"), system_errors=(),
        quote=Quote(D(3000), D("3000.1"), WED - 100), bars_ok=True, bars_note="", book_ok=True,
        side=Side.LONG, stop=D(2970), target=D(3060), expires_ts=WED + 1000, equity=D(10_000),
        day_start_equity=D(10_000), week_start_equity=D(10_000), open_risk=D(0),
        open_trades=0, peak_equity=D(10_000), related_trade="", related_risk=D(0), events=(),
    )  # fmt: skip
    return replace(base, **changes)


def test_everything_in_order_is_eligible():
    r = evaluate(good_input())
    assert r.verdict is Verdict.ELIGIBLE, r.primary
    assert r.primary is None and r.size and r.size.ok and r.entry == D("3000.2")
    assert [c.order for c in r.checks] == sorted(c.order for c in r.checks) and len(r.checks) == 21


S = Settings(news_checked_day="2025-10-15")
FAILURES = [
    ({"system_errors": ("disk full",)}, "SYSTEM_HEALTH"),
    ({"settings": S.model_copy(update={"kill_switch": True})}, "KILL_SWITCH"),
    ({"inst": INSTRUMENTS["BTC-PERP"]}, "INSTRUMENT_ALLOWED"),
    ({"quote": Quote(D(3000), D(3001), WED - 15_001)}, "DATA_FRESH"),
    ({"quote": Quote(D(3000), D(3001), WED + 60_000)}, "DATA_FRESH"),
    ({"quote": None}, "DATA_FRESH"),
    ({"bars_ok": False}, "DATA_QUALITY"),
    ({"book_ok": False}, "DATA_QUALITY"),
    ({"quote": Quote(D(3002), D(3001), WED)}, "DATA_QUALITY"),
    ({"now": WED + 3 * 86_400_000}, "DATA_FRESH"),
    ({"settings": Settings(news_checked_day="2025-10-14")}, "NEWS_CHECKED"),
    ({"events": ((WED + 30 * 60_000, "CPI"),)}, "NEWS_WINDOW"),
    ({"expires_ts": WED}, "SETUP_CURRENT"),
    ({"stop": D(3001)}, "LEVELS_VALID"),
    ({"target": D(3000)}, "LEVELS_VALID"),
    ({"stop": D(2995)}, "COST_SHARE"),
    ({"target": D(3009)}, "TARGET_WORTH"),
    ({"equity": D("0.5"), "day_start_equity": D("0.5"), "week_start_equity": D("0.5")}, "POSITION_SIZE"),
    ({"equity": D(9_800)}, "DAILY_LOSS"),
    ({"equity": D(9_500), "day_start_equity": D(9_500)}, "WEEKLY_LOSS"),
    ({"open_risk": D(190)}, "OPEN_RISK"),
    ({"open_trades": 3}, "OPEN_TRADES"),
    ({"peak_equity": D("11111.2")}, "DRAWDOWN"),
    ({"related_trade": "Ether perpetual"}, "RELATED_MARKET"),
]


@pytest.mark.parametrize("change,code", FAILURES)
def test_each_failure_blocks_with_its_reason(change, code):
    r = evaluate(good_input(**change))
    assert r.verdict is Verdict.BLOCKED
    assert r.primary and r.primary.code == code


def test_weekend_blocks_gold():
    sat = WED + 3 * 86_400_000
    r = evaluate(
        good_input(
            now=sat,
            quote=Quote(D(3000), D(3001), sat),
            expires_ts=sat + 1,
            settings=Settings(news_checked_day="2025-10-18"),
        )
    )
    assert r.primary and r.primary.code == "MARKET_HOURS"


@pytest.mark.parametrize("position", range(len(CHECKS)))
def test_a_crash_in_any_check_blocks(monkeypatch, position):
    def boom(_):
        raise RuntimeError("bug")

    broken = [*CHECKS]
    broken[position] = (*broken[position][:3], boom)
    monkeypatch.setattr(gate_mod, "CHECKS", tuple(broken))
    r = evaluate(good_input())
    assert r.verdict is Verdict.BLOCKED
    assert r.primary and r.primary.code == "SYSTEM_ERROR"


@pytest.mark.parametrize("bad", ["NaN", "Infinity", "-Infinity", "0", "-1"])
@pytest.mark.parametrize("field", ["stop", "target", "equity", "day_start_equity", "week_start_equity", "open_risk"])
def test_odd_numbers_never_pass(field, bad):
    if field == "open_risk" and bad == "0":
        pytest.skip("a normal value")
    assert evaluate(good_input(**{field: D(bad)})).verdict is Verdict.BLOCKED


@given(st.lists(st.sampled_from(FAILURES), min_size=1, max_size=4))
def test_main_reason_is_the_first_failure(changes):
    merged = {}
    for change, _ in changes:
        merged |= change
    r = evaluate(good_input(**merged))
    failed = [c for c in r.checks if not c.passed]
    # Later changes can cure earlier ones, so a mix may be fine. The rule is: any failure means BLOCKED.
    assert (r.verdict is Verdict.BLOCKED) == bool(failed)
    assert r.primary == min(failed, key=lambda c: c.order, default=None)


def new_book() -> LedgerBook:
    db = sqlite3.connect(":memory:")
    db.executescript(SCHEMA)
    return LedgerBook(db)


class LedgerMachine(RuleBasedStateMachine):
    def __init__(self):
        super().__init__()
        self.book = new_book()
        self.expected = {n: D(0) for n in LedgerName}
        self.ts = 0

    @rule(name=st.sampled_from(LedgerName), kind=st.sampled_from(Kind), amount=st.decimals(-500, 500, places=2))
    def post(self, name, kind, amount):
        self.ts += 1
        try:
            self.book.post(
                name, kind, amount, self.ts, meta={"asset": "BTC", "quantity": "1"} if name == "INVESTING" else None
            )
        except LedgerError:
            return
        if name == "INVESTING":
            self.expected[name] += amount
        else:
            self.expected[name] += amount

    @rule(tx=st.integers(1, 40))
    def reverse(self, tx):
        self.ts += 1
        row = self.book.db.execute("SELECT ledger, amount FROM ledger WHERE id=?", (tx,)).fetchone()
        try:
            self.book.reverse(tx, self.ts)
        except LedgerError:
            return
        self.expected[LedgerName(row[0])] -= D(row[1])

    @rule(a=st.sampled_from(LedgerName), b=st.sampled_from(LedgerName))
    def transfer(self, a, b):
        with pytest.raises(LedgerError):
            self.book.transfer(a, b, D(1))

    @invariant()
    def adds_up(self):
        for n in LedgerName:
            assert self.book.balance(n) == self.expected[n]
            assert self.book.verify(n)


TestLedgerMachine = LedgerMachine.TestCase
TestLedgerMachine.settings = settings(max_examples=40, stateful_step_count=25, deadline=None)


def test_reversing_a_reversal_restores():
    b = new_book()
    tx = b.post(LedgerName.PAPER, Kind.DEPOSIT, D(100), 1)
    r = b.reverse(tx.id, 2)
    assert b.balance(LedgerName.PAPER) == 0
    b.reverse(r.id, 3)
    assert b.balance(LedgerName.PAPER) == 100
    with pytest.raises(LedgerError):
        b.reverse(tx.id, 4)


def test_ledger_cannot_be_edited_and_tampering_shows():
    b = new_book()
    b.post(LedgerName.PAPER, Kind.DEPOSIT, D(100), 1)
    b.post(LedgerName.PAPER, Kind.TRADE_PNL, D(5), 2)
    for sql in ("UPDATE ledger SET amount='9'", "DELETE FROM ledger"):
        with pytest.raises(sqlite3.IntegrityError):
            b.db.execute(sql)
    b.db.execute("DROP TRIGGER ledger_no_update")
    b.db.execute("UPDATE ledger SET amount='101' WHERE seq=1")
    assert not b.verify(LedgerName.PAPER)


def test_investing_average_cost_and_order_of_reversals():
    b = new_book()
    b1 = b.invest(Kind.BUY, "BTC", D(1), D(100), D(0), 1)
    b.invest(Kind.BUY, "BTC", D(1), D(200), D(2), 2)
    sale = b.invest(Kind.SELL, "BTC", D("1.5"), D(300), D(1), 3)
    h = b.holdings()[0]
    assert (h.quantity, h.cost, h.average_price) == (D("0.5"), D("75.5"), D(151))
    assert b.balance(LedgerName.INVESTING) == D(-100) - 202 + 449
    with pytest.raises(LedgerError):
        b.invest(Kind.SELL, "BTC", D(1), D(300), D(0), 4)
    with pytest.raises(LedgerError):
        b.reverse(b1.id, 5)
    b.reverse(sale.id, 6)
    b.reverse(b1.id, 7)
    assert b.holdings()[0].quantity == 1


def test_day_start_balance():
    b = new_book()
    b.post(LedgerName.PAPER, Kind.DEPOSIT, D(100), 10)
    b.post(LedgerName.PAPER, Kind.TRADE_PNL, D(-5), 20)
    assert b.balance(LedgerName.PAPER, before_ts=20) == 100


def test_stop_wins_when_a_bar_touches_both():
    assert fills.exit_on_range(True, 90.0, 110.0, 100.0, 120.0, 80.0, 0.0, 0.5) == (89.5, "STOP")
    assert fills.exit_on_range(False, 110.0, 90.0, 100.0, 120.0, 80.0, 0.0, 0.5) == (110.5, "STOP")


def test_a_gap_through_the_stop_fills_at_the_worse_price():
    assert fills.exit_on_range(True, D(90), D(110), D(85), D(88), D(80), D(0), D(1)) == (D(84), "STOP")
    assert fills.exit_on_range(False, D(110), D(90), D(115), D(120), D(112), D(0), D(1)) == (D(116), "STOP")


def test_spread_is_paid_on_exit():
    assert fills.exit_on_range(True, 90.0, 110.0, 100.0, 110.2, 95.0, 0.25, 0.0) is None
    assert fills.exit_on_range(True, 90.0, 110.0, 100.0, 110.25, 95.0, 0.25, 0.0) == (110.0, "TARGET")
    assert fills.exit_on_range(False, 110.0, 90.0, 100.0, 105.0, 89.8, 0.25, 0.0) is None


@given(st.booleans(), st.floats(50, 150), st.floats(0, 5), st.floats(0, 5), st.floats(0, 2), st.floats(0, 2))
def test_exit_is_never_better_than_the_stop_or_target(is_long, first, up, down, half, slip):
    stop, target = (90.0, 110.0) if is_long else (110.0, 90.0)
    hit = fills.exit_on_range(is_long, stop, target, first, first + up, first - down, half, slip)
    if hit:
        price, reason = hit
        good = price <= stop if is_long else price >= stop
        assert (reason == "STOP" and good) or (reason == "TARGET" and price == target)
