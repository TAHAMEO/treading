"""Commands, paper trades, the time the app was closed, alerts and settings, on a real database."""

import json
from decimal import Decimal as D

import pytest

from marketmind.core.instruments import INSTRUMENTS
from marketmind.core.types import TIMEFRAMES, Bar, Quote, Setup, Side
from marketmind.data.demo import DemoFeed
from marketmind.engine.app import Engine
from marketmind.engine.commands import Commands
from marketmind.ledger.ledger import LedgerName

NOW = 1_760_536_800_000  # Wednesday 15 October 2025, 14:00 UTC


class World:
    def __init__(self, folder, clock):
        self.clock = clock
        self.e = Engine(folder, online=False)
        self.c = Commands(self.e)
        self.n = 0
        self.demo = DemoFeed(self.e.states["DEMO-GOLD"])
        self.demo.build_history(self.now)
        self.e.states["DEMO-GOLD"].connected = True
        self.demo.step(self.now)
        self.e.tick(self.now)

    @property
    def now(self):
        return self.clock[0]

    def do(self, name, command_id=None, /, **payload):
        self.n += 1
        return self.c.run(command_id or f"command-{self.n:04}", name, payload)

    def price(self, symbol, price, spread="0.2", ts=None):
        half = D(spread) / 2
        self.e.states[symbol].quote = Quote(D(str(price)) - half, D(str(price)) + half, ts or self.now)

    def advance(self, ms):
        self.clock[0] += ms


@pytest.fixture
def w(tmp_path, monkeypatch):
    clock = [NOW]
    for module in ("engine.app", "engine.commands", "engine.duties", "engine.assistant", "api.views", "api.record_views",
                   "api.reports"):  # fmt: skip
        monkeypatch.setattr(f"marketmind.{module}.now_ms", lambda: clock[0])
    world = World(tmp_path, clock)
    yield world
    world.e.db.close()
    world.e.market_db.close()


def funded(w, **trade):
    assert w.do("ADD_ENTRY", ledger="PRACTICE", kind="DEPOSIT", amount="10000")["ok"]
    mid = w.e.states["DEMO-GOLD"].quote.mid
    r = w.do("OPEN_OWN_TRADE", symbol="DEMO-GOLD", side=trade.get("side", "long"),
             stop=str(mid - 10 if trade.get("side", "long") == "long" else mid + 10),
             target=str(mid + 20 if trade.get("side", "long") == "long" else mid - 20))  # fmt: skip
    assert r["ok"], r
    return mid, r["trade_id"]


def test_open_then_stop_books_the_loss_once(w):
    mid, trade_id = funded(w)
    t = w.e.broker.open_trades()[0]
    assert t.entry == mid + D("0.1") + D("0.1") and t.risk <= 50
    w.advance(1000)
    w.price("DEMO-GOLD", mid - 11)
    w.e._watch_trades(w.now)
    w.e._watch_trades(w.now)
    assert w.e.broker.open_trades() == []
    row = w.e.db.execute("SELECT * FROM trades WHERE id = ?", (trade_id,)).fetchone()
    assert row["exit_reason"] == "STOP" and D(row["exit"]) == mid - D("11.1") - D("0.1"), "a gap fills at the worse price"
    balance = w.e.ledger.balance(LedgerName.PRACTICE)
    assert balance == 10_000 + D(row["gross"]) - D(row["costs"]) < 10_000
    assert w.e.ledger.balance(LedgerName.PAPER) == 0


def test_target_for_a_short(w):
    mid, _ = funded(w, side="short")
    w.price("DEMO-GOLD", mid - 25)
    w.e._watch_trades(w.now)
    row = w.e.db.execute("SELECT * FROM trades").fetchone()
    assert row["exit_reason"] == "TARGET" and D(row["exit"]) == mid - 20
    assert w.e.ledger.balance(LedgerName.PRACTICE) > 10_000


def test_stale_price_never_closes_a_trade(w):
    mid, trade_id = funded(w)
    w.price("DEMO-GOLD", mid - 50, ts=w.now)
    w.advance(16_000)
    w.e._watch_trades(w.now)
    assert len(w.e.broker.open_trades()) == 1
    assert "live price" in w.do("CLOSE_TRADE", trade_id=trade_id)["error"]


def test_stop_hit_while_the_app_was_closed(w):
    mid, _ = funded(w)
    state, step = w.e.states["DEMO-GOLD"], TIMEFRAMES["1m"]
    m = float(mid)
    w.advance(10 * step)
    start = NOW - NOW % step
    rows = [Bar(start + i * step, m, m + 1, m - (30 if i == 4 else 1), m, 1.0) for i in range(10)]
    state.bars["1m"] = [b for b in state.bars["1m"] if b.ts < start] + rows
    w.price("DEMO-GOLD", mid + 5)
    w.e._watch_trades(w.now)
    row = w.e.db.execute("SELECT * FROM trades").fetchone()
    assert (row["status"], row["exit_reason"], row["closed_ts"]) == ("CLOSED", "STOP", start + 5 * step)


def test_offline_time_without_candles_waits_instead_of_guessing(w):
    mid, _ = funded(w)
    w.advance(3 * 3_600_000)
    w.price("DEMO-GOLD", mid - 50)
    w.e._watch_trades(w.now)
    assert len(w.e.broker.open_trades()) == 1


def test_time_limit(w):
    mid, _ = funded(w)
    w.e.db.execute("UPDATE trades SET expires_ts = ?", (w.now + 1000,))
    w.advance(1000)
    w.price("DEMO-GOLD", mid)
    w.e._watch_trades(w.now)
    assert w.e.db.execute("SELECT exit_reason FROM trades").fetchone()[0] == "TIME"


def test_same_command_twice_works_once(w):
    a = w.do("ADD_ENTRY", "same-id-0001", ledger="PAPER", kind="DEPOSIT", amount="100")
    b = w.do("ADD_ENTRY", "same-id-0001", ledger="PAPER", kind="DEPOSIT", amount="100")
    assert a == b and w.e.ledger.balance(LedgerName.PAPER) == 100
    c = w.do("ADD_ENTRY", "same-id-0001", ledger="PAPER", kind="DEPOSIT", amount="999")
    assert not c["ok"] and w.e.ledger.balance(LedgerName.PAPER) == 100


@pytest.mark.parametrize(
    "kind,payload",
    [
        ("NOPE", {}),
        ("ADD_ENTRY", {"ledger": "PAPER", "kind": "TRADE_PNL", "amount": "50"}),
        ("ADD_ENTRY", {"ledger": "PAPER", "kind": "DEPOSIT", "amount": "NaN"}),
        ("ADD_ENTRY", {"ledger": "PAPER", "kind": "DEPOSIT", "amount": "-5"}),
        ("ADD_ENTRY", {"ledger": "PAPER", "kind": "WITHDRAWAL", "amount": "5"}),
        ("ADD_ENTRY", {"ledger": "INVESTING", "kind": "DEPOSIT", "amount": "5"}),
        ("UPDATE_SETTINGS", {"changes": {"risk_per_trade_pct": "50"}}),
        ("UPDATE_SETTINGS", {"changes": {"live_trading": True}}),
        ("UPDATE_SETTINGS", {"changes": {"news_checked_day": "2025-10-15"}}),
        ("OPEN_OWN_TRADE", {"symbol": "DEMO-GOLD", "side": "long", "stop": "Infinity", "target": "5"}),
        ("OPEN_OWN_TRADE", {"symbol": "NOPE", "side": "long", "stop": "1", "target": "5"}),
        ("TAKE_SETUP", {"setup_id": "missing"}),
        ("CLOSE_TRADE", {"trade_id": 99}),
        ("REVERSE_ENTRY", {"entry_id": 99}),
        ("ADD_INVESTMENT", {"kind": "SELL", "asset": "BTC", "quantity": "1", "price": "5"}),
        ("DOWNLOAD_HISTORY", {"symbol": "XAUUSD"}),
        ("RUN_STUDY", {"symbol": "XAU-PERP", "strategy": "x", "timeframe": "1h", "cost_symbol": "XAU-PERP"}),
    ],
)
def test_bad_commands_are_refused_and_change_nothing(w, kind, payload):
    before = w.e.settings
    r = w.do(kind, **payload)
    assert not r["ok"] and r["error"]
    assert w.e.settings == before
    assert w.e.db.execute("SELECT COUNT(*) FROM ledger").fetchone()[0] == 0


def test_a_crash_inside_a_command_rolls_back(w, monkeypatch):
    def half_done(p, now):
        w.e.db.execute("INSERT INTO events(ts, name) VALUES (1, 'x')")
        raise RuntimeError("bug")

    w.c.table["CONFIRM_NEWS"] = (w.c.table["CONFIRM_NEWS"][0], half_done)
    assert not w.do("CONFIRM_NEWS")["ok"]
    assert w.e.db.execute("SELECT COUNT(*) FROM events").fetchone()[0] == 0


def test_paper_losses_cannot_be_reversed_away(w):
    mid, _ = funded(w)
    w.price("DEMO-GOLD", mid - 20)
    w.e._watch_trades(w.now)
    loss = next(t for t in w.e.ledger.entries(LedgerName.PRACTICE) if t.kind == "TRADE_PNL")
    assert "hide a loss" in w.do("REVERSE_ENTRY", entry_id=loss.id)["error"]


def test_a_deposit_cannot_hide_a_daily_loss(w):
    mid, _ = funded(w)
    w.price("DEMO-GOLD", mid - 20)
    w.e._watch_trades(w.now)
    before = w.e.account(LedgerName.PRACTICE, w.now)
    w.do("ADD_ENTRY", ledger="PRACTICE", kind="DEPOSIT", amount="5000")
    after = w.e.account(LedgerName.PRACTICE, w.now)
    assert before["day_start"] - before["equity"] == after["day_start"] - after["equity"] > 0


def test_kill_switch_stops_new_trades(w):
    funded(w)
    assert w.do("UPDATE_SETTINGS", changes={"kill_switch": True})["ok"]
    mid = w.e.states["DEMO-GOLD"].quote.mid
    r = w.do("OPEN_OWN_TRADE", symbol="DEMO-GOLD", side="long", stop=str(mid - 10), target=str(mid + 20))
    assert "stop switch" in r["error"]


def test_settings_survive_a_restart(w, tmp_path):
    w.do("UPDATE_SETTINGS", changes={"risk_per_trade_pct": "1.25"})
    other = Engine(tmp_path, online=False)
    assert other.settings.risk_per_trade_pct == D("1.25")
    other.db.close()


def test_setup_can_be_taken_once_and_expires(w):
    w.do("ADD_ENTRY", ledger="PRACTICE", kind="DEPOSIT", amount="10000")
    mid = float(w.e.states["DEMO-GOLD"].quote.mid)
    s = Setup("s1", "DEMO-GOLD", "15m", "squeeze_breakout", Side.LONG, w.now, w.now + 5000, mid, mid - 10, mid + 20, "x")
    w.e.setups["s1"] = s
    assert w.do("TAKE_SETUP", setup_id="s1")["ok"]
    assert "already" in w.do("TAKE_SETUP", setup_id="s1")["error"]
    trade = w.e.db.execute("SELECT evidence FROM trades").fetchone()
    assert len(json.loads(trade[0])["readings"]) == 21
    w.advance(5000)
    w.demo.step(w.now)
    w.e.tick(w.now)
    assert "s1" not in w.e.setups


def test_alert_fires_once(w):
    mid = w.e.states["DEMO-GOLD"].quote.mid
    assert w.do("ADD_ALERT", symbol="DEMO-GOLD", price=str(mid + 5))["ok"]
    for bump in (1, 6, 7):
        w.price("DEMO-GOLD", mid + bump)
        w.e._watch_alerts(w.now)
    assert sum(n["kind"] == "alert" for n in w.e.notices) == 1


def test_crypto_is_view_only_until_switched_on(w):
    state = w.e.states["BTC-PERP"]
    assert INSTRUMENTS["BTC-PERP"].is_crypto and not w.e.settings.crypto_paper_trading
    state.quote = Quote(D(50000), D(50001), w.now)
    r = w.do("OPEN_OWN_TRADE", symbol="BTC-PERP", side="long", stop="49000", target="53000")
    assert "view-only" in r["error"]


def test_tampered_records_block_everything(w, tmp_path):
    w.do("ADD_ENTRY", ledger="PAPER", kind="DEPOSIT", amount="10")
    w.e.db.execute("DROP TRIGGER ledger_no_update")
    w.e.db.execute("UPDATE ledger SET amount = '99999'")
    other = Engine(tmp_path, online=False)
    assert "changed outside the app" in other.system_errors(w.now)[0]
    other.db.close()


def test_demo_runs_for_hours_without_a_gap(w):
    state = w.e.states["DEMO-GOLD"]
    for _ in range(800):
        w.advance(20_000)
        w.demo.step(w.now)
        w.e.tick(w.now)
    for name in TIMEFRAMES:
        status, text = state.bars_status(name, w.now)
        assert status == "VERIFIED", (name, text)
        assert all(b.is_valid() for b in state.bars[name])
    assert all(r.availability == "VERIFIED" or r.id == "large_traders" for r in w.e.readings("DEMO-GOLD", "15m", w.now))
