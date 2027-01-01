"""The parts that run by themselves: sockets, loops, research jobs, the start-up command, and random API input."""

import asyncio
import importlib
import json
import sys
from dataclasses import replace
from decimal import Decimal as D

import httpx
import pytest
import schemathesis
from hypothesis import HealthCheck, settings

import marketmind.__main__ as main_module
from marketmind.api.server import create_app
from marketmind.core.instruments import INSTRUMENTS
from marketmind.core.types import TIMEFRAMES
from marketmind.data import history, mt5_readonly, okx
from marketmind.engine.app import Engine
from marketmind.engine.commands import Commands
from marketmind.engine.market import BUILT_FROM, MarketState
from tests.helpers import START, STEP, random_bars
from tests.test_data import FakeTerminal, mt5
from tests.test_engine import funded, w  # noqa: F401


def bars_until(now, step=TIMEFRAMES["15m"], count=300):
    """Random candles whose last one is still forming at `now`."""
    rows = random_bars(count, step=step)
    shift = now - now % step - rows[-1].ts
    return [replace(b, ts=b.ts + shift, closed=b.ts + shift + step <= now) for b in rows]


# --- the rest of the commands -------------------------------------------------------------------------
def test_events_alerts_notes_and_manual_close(w):  # noqa: F811
    e = w.e
    event = w.do("ADD_EVENT", ts=w.now + 60_000, name=" Jobs report ")
    assert e.db.execute("SELECT name FROM events").fetchone()[0] == "Jobs report"
    assert w.do("DELETE_EVENT", id=event["id"])["ok"] and not e.db.execute("SELECT * FROM events").fetchall()
    alert = w.do("ADD_ALERT", symbol="DEMO-GOLD", price="1")
    assert w.do("DELETE_ALERT", id=alert["id"])["ok"] and not e.db.execute("SELECT * FROM alerts").fetchall()
    assert not w.do("ADD_ALERT", symbol="XAUUSD", price="1")["ok"]
    assert not w.do("OPEN_OWN_TRADE", symbol="XAUUSD", side="long", stop="1", target="5")["ok"]
    mid, trade_id = funded(w)
    assert w.do("NOTE_TRADE", trade_id=trade_id, note="why")["ok"] and not w.do("NOTE_TRADE", trade_id=77, note="x")["ok"]
    assert "Close your open trades" in w.do("ADD_ENTRY", ledger="PRACTICE", kind="WITHDRAWAL", amount="5")["error"]
    w.price("DEMO-GOLD", mid + 5)
    w.e._watch_trades(w.now)
    r = w.do("CLOSE_TRADE", trade_id=trade_id)
    row = e.db.execute("SELECT * FROM trades").fetchone()
    assert (
        r["ok"]
        and row["exit_reason"] == "MANUAL"
        and row["note"] == "why"
        and D(r["net"]) == D(row["gross"]) - D(row["costs"])
    )
    assert not w.do("CLOSE_TRADE", trade_id=trade_id)["ok"]
    assert w.do("ADD_ENTRY", ledger="PRACTICE", kind="WITHDRAWAL", amount="5")["ok"]


def test_your_own_trade_keeps_its_note(w):  # noqa: F811
    w.do("ADD_ENTRY", ledger="PRACTICE", kind="DEPOSIT", amount="10000")
    mid = w.e.states["DEMO-GOLD"].quote.mid
    assert w.do("OPEN_OWN_TRADE", symbol="DEMO-GOLD", side="short", stop=str(mid + 10), target=str(mid - 20), note=" idea ")[
        "ok"
    ]
    assert w.e.db.execute("SELECT note FROM trades").fetchone()[0] == "idea"


def test_news_blocks_real_markets_only(w):  # noqa: F811
    w.do("ADD_ENTRY", ledger="PAPER", kind="DEPOSIT", amount="10000")
    w.price("XAUUSD", 3600)
    state = w.e.states["XAUUSD"]
    state.connected = True
    state.merge_bars("15m", bars_until(w.now), w.now)
    trade = {"symbol": "XAUUSD", "side": "long", "stop": "3580", "target": "3660"}
    assert "calendar" in w.do("OPEN_OWN_TRADE", **trade)["error"]
    w.do("CONFIRM_NEWS")
    w.do("ADD_EVENT", ts=w.now + 10 * 60_000, name="Rate decision")
    assert "Rate decision" in w.do("OPEN_OWN_TRADE", **trade)["error"]
    w.do("DELETE_EVENT", id=1)
    state.lost_connection("gone")
    assert "no live price" in w.do("OPEN_OWN_TRADE", **trade)["error"], "a lost connection stops trades at once"
    state.connected = True
    assert w.do("OPEN_OWN_TRADE", **trade)["ok"]


def test_records_and_investments_can_be_reversed(w):  # noqa: F811
    buy = w.do("ADD_INVESTMENT", kind="BUY", asset="GOLD", quantity="2", price="100", fee="1")
    assert w.e.ledger.holdings()[0].cost == 201
    assert w.do("REVERSE_ENTRY", entry_id=buy["entry_id"])["ok"] and w.e.ledger.holdings() == []
    assert not w.do("REVERSE_ENTRY", entry_id=buy["entry_id"])["ok"]


async def test_research_job_from_history_to_saved_result(tmp_path):
    e = Engine(tmp_path, online=False)
    c = Commands(e)
    run = {"symbol": "XAU-PERP", "strategy": "squeeze_breakout", "timeframe": "1h", "cost_symbol": "XAUUSD"}

    async def finish():
        assert "already running" in c.run("job-second", "RUN_STUDY", run)["error"]
        while e.job["running"]:
            await asyncio.sleep(0.01)

    # Short waits on purpose: the job runs in the same loop.
    assert c.run("job-empty1", "RUN_STUDY", run)["ok"]
    await finish()
    assert e.job["error"], "without history it explains itself"
    history.store(e.market_db, "XAU-PERP", random_bars(12_000, 3))
    for n in (1, 2):
        assert c.run(f"job-real-{n}", "RUN_STUDY", run)["ok"]
        while e.job["running"]:
            await asyncio.sleep(0.01)
        assert e.job == {"running": False, "text": "Finished.", "error": ""}
    assert e.db.execute("SELECT COUNT(*) FROM research").fetchone()[0] == 2
    assert e.db.execute("SELECT COUNT(*) FROM trials").fetchone()[0] == 24, "the same test twice is not counted twice"
    assert "offline" in c.run("job-offline", "DOWNLOAD_HISTORY", {"symbol": "XAU-PERP"})["error"]
    assert not c.run("job-demo-1", "RUN_STUDY", {**run, "cost_symbol": "DEMO-GOLD"})["ok"]
    await e.stop()


async def test_every_test_runs_once_and_is_not_repeated(tmp_path, monkeypatch):
    e = Engine(tmp_path, online=False)
    c = Commands(e)

    async def finish(name):
        assert c.run(name, "RUN_ALL_STUDIES", {})["ok"]
        while e.job["running"]:
            await asyncio.sleep(0.01)
        return e.job

    assert "Download the history" in (await finish("all-empty"))["error"]
    history.store(e.market_db, "XAU-PERP", random_bars(8_000, 3))
    history.store(e.market_db, "ETH-PERP", random_bars(8_000, 4))
    assert (await finish("all-first"))["error"] == ""
    count = "SELECT COUNT(*), COUNT(DISTINCT symbol || cost_profile || strategy || timeframe) FROM research"
    # 2 ideas on 3 candle lengths and 3 on 4: on gold with two kinds of costs, and on Ether.
    assert tuple(e.db.execute(count).fetchone()) == (54, 54)
    e.db.execute("DELETE FROM research WHERE id = 5")
    assert (await finish("all-again"))["error"] == ""
    assert tuple(e.db.execute(count).fetchone()) == (54, 54), "only the missing one was run"
    history.store(e.market_db, "ETH-PERP", random_bars(8_001, 4)[-1:])
    await finish("all-newer")
    assert e.db.execute(count).fetchone()[0] == 72, "new candles mean new tests, for that market only"
    newest = json.loads(e.db.execute("SELECT body FROM research ORDER BY id DESC").fetchone()[0])
    versions = {r[0].split("|", 1)[1] for r in e.db.execute("SELECT key FROM trials")}
    stored = e.db.execute("SELECT COUNT(*) FROM trials").fetchone()[0]
    assert len(versions) == e.tries() < stored, "the same version on newer data is not a new try"
    # The bar also counts versions with too few trades to be scored: 2 ideas of 6 settings, 3 of 1, 18 yardsticks each.
    planned = 3 * (2 * 3 * 24 + 3 * 4 * 19)
    assert planned - 250 < newest["trials"] <= planned and len(versions) <= planned
    await e.stop()


# --- live connections ---------------------------------------------------------------------------------
class FakeSocket:
    def __init__(self, messages):
        self.messages, self.sent = list(messages), []

    async def __aenter__(self):
        return self

    async def __aexit__(self, *_):
        return None

    async def send(self, text):
        self.sent.append(text)

    async def recv(self):
        if not self.messages:
            raise OSError("closed")
        return self.messages.pop(0)


def sockets(monkeypatch, *scripts):
    made = [FakeSocket(s) for s in scripts]
    queue = list(made)

    def connect(*_, **__):
        if not queue:
            raise asyncio.CancelledError
        return queue.pop(0)

    monkeypatch.setattr(okx.websockets, "connect", connect)
    return made


def book_message(action, prev, seq, bid):
    row = {
        "bids": [[str(bid), "5", "0", "1"]],
        "asks": [["3601", "5", "0", "1"]],
        "ts": str(START),
        "seqId": seq,
        "prevSeqId": prev,
    }
    return json.dumps({"arg": {"channel": "books", "instId": "X"}, "action": action, "data": [row]})


async def test_socket_session_resyncs_after_a_gap(monkeypatch):
    async with httpx.AsyncClient(
        transport=httpx.MockTransport(lambda _: httpx.Response(200, json={"code": "0", "data": []}))
    ) as c:
        state = MarketState(INSTRUMENTS["XAU-PERP"])
        feed = okx.OkxFeed(state, okx.OkxRest(c))
        good, gap = book_message("snapshot", -1, 1, 3600), book_message("update", 7, 9, 3599)
        made = sockets(monkeypatch, [good, "pong", gap], [book_message("snapshot", -1, 20, 3598)])
        await feed._socket_once()
        assert '"books"' in made[0].sent[0] and state.book.gaps == 1 and state.book.best() is None
        with pytest.raises(OSError):
            await feed._socket_once()
        assert float(state.quote.bid) == 3598


async def test_candle_loop_survives_refusals_and_keeps_going(monkeypatch):
    state = MarketState(INSTRUMENTS["XAU-PERP"])
    calls = []

    class Rest:
        async def bars(self, venue, name, count):
            calls.append((name, count))
            if len(calls) == 1:
                raise okx.OkxError("Too many requests")
            whole = {"1h": 1500, "30m": 5000}.get(name, 900)
            assert count == (300 if len(calls) <= 8 else whole), "a short first look, then the older part"
            return bars_until(okx.now_ms(), TIMEFRAMES[name])

    feed = okx.OkxFeed(state, Rest())

    async def stop_after(_):
        assert set(state.bars) == set(TIMEFRAMES), "the refused one was asked again"
        raise asyncio.CancelledError

    monkeypatch.setattr(okx.asyncio, "sleep", stop_after)
    with pytest.raises(asyncio.CancelledError):
        await feed._bars_loop()
    names = [name for name, _ in calls]
    assert names.count("1m") == 2 and not {"10m", "3h"} & set(names), "those two are built from smaller candles"


async def test_mt5_loop_connects_reads_and_reports_a_lost_terminal(monkeypatch):
    terminal = FakeTerminal()
    feed, state = mt5(monkeypatch, terminal)
    steps = []
    real = asyncio.sleep

    async def fast(delay):
        steps.append(delay)
        if delay == 30:
            raise asyncio.CancelledError
        n = mt5_readonly.now_ms()
        terminal.now = n
        from types import SimpleNamespace

        terminal.tick = SimpleNamespace(bid=3000.0 + len(steps), ask=3000.3 + len(steps), time_msc=n + 7_200_000)
        if len(steps) > 4:
            terminal.symbol_info_tick = lambda _: 1 / 0
        await real(0)

    monkeypatch.setattr(mt5_readonly.asyncio, "sleep", fast)
    with pytest.raises(asyncio.CancelledError):
        await feed.run()
    assert set(state.bars) == set(TIMEFRAMES)
    assert not state.connected and "MT5 stopped answering" in state.message


async def test_mt5_without_the_program_explains_itself(monkeypatch):
    state = MarketState(INSTRUMENTS["XAUUSD"])
    monkeypatch.setattr(mt5_readonly.keyring, "get_password", lambda *_: "x")
    monkeypatch.setitem(sys.modules, "MetaTrader5", None)
    with pytest.raises(mt5_readonly.Mt5Error, match="Windows"):
        mt5_readonly.Mt5Feed(state, 1, "S", "XAUUSD").connect()


@pytest.mark.skipif(sys.platform != "win32", reason="the MetaTrader5 package exists only for Windows")
def test_the_real_mt5_package_has_everything_the_app_uses():
    real = importlib.import_module("MetaTrader5")
    used = mt5_readonly._Terminal
    names = [*used.__annotations__, *(n for n in vars(used) if not n.startswith("_"))]
    assert len(names) == 19 and [n for n in names if not hasattr(real, n)] == []
    native = [t for t in TIMEFRAMES if t not in BUILT_FROM]
    codes = {t: getattr(real, n) for t, n in zip(native, used.__annotations__, strict=True)}
    assert codes == {"1m": 1, "5m": 5, "15m": 15, "30m": 30, "1h": 16385, "2h": 16386, "4h": 16388, "1d": 16408}
    # No terminal is installed here, so every question must come back empty and never as an invented number.
    assert real.account_info() is None and real.symbol_info_tick("XAUUSD") is None and real.last_error()[0] != 1
    assert not real.positions_get() and not real.symbols_get() and not real.history_deals_get(0, 1)


async def test_engine_starts_and_stops_cleanly(tmp_path):
    e = Engine(tmp_path, online=False)
    await e.start()
    await asyncio.sleep(1.2)
    assert e.states["DEMO-GOLD"].quote is not None and not e.system_errors(okx.now_ms())
    c = Commands(e)
    assert c.run("mt5-switch-on", "UPDATE_SETTINGS", {"changes": {"mt5_login": 5, "mt5_server": "S", "mt5_enabled": True}})[
        "ok"
    ]
    assert e.states["XAUUSD"].message == "Connecting to MT5."
    for _ in range(100):
        await asyncio.sleep(0.1)
        if e.states["XAUUSD"].message != "Connecting to MT5.":
            break
    assert "password" in e.states["XAUUSD"].message.lower() or "Windows" in e.states["XAUUSD"].message
    await e.stop()
    again = Engine(tmp_path, online=False)
    assert again.settings.mt5_login == 5
    again.db.close()
    again.market_db.close()


# --- start-up command ---------------------------------------------------------------------------------
def test_a_second_start_opens_the_first_instead(monkeypatch, tmp_path, capsys):
    import socket

    with socket.socket() as taken:
        taken.bind(("127.0.0.1", 0))
        taken.listen()
        port = taken.getsockname()[1]
        monkeypatch.setattr("sys.argv", ["marketmind", "--port", str(port), "--data", str(tmp_path), "--no-window"])
        with pytest.raises(SystemExit):
            main_module.main()
    assert "Another program" in capsys.readouterr().out
    monkeypatch.setattr(main_module, "already_running", lambda _: True)
    main_module.main()
    assert "already running" in capsys.readouterr().out


# --- random input to every address ----------------------------------------------------------------------
@pytest.fixture(scope="module")
def schema(tmp_path_factory):
    engine = Engine(tmp_path_factory.mktemp("fuzz"), online=False)
    app = create_app(engine)
    return schemathesis.openapi.from_asgi("/openapi.json", app, headers={"Host": "127.0.0.1:8750"})


fuzz = schemathesis.pytest.from_fixture("schema")


@fuzz.parametrize()
@settings(max_examples=25, deadline=None, suppress_health_check=list(HealthCheck))
def test_no_input_can_crash_the_server(case):
    if "password" in case.path or (case.path == "/api/claude" and case.method == "POST"):
        pytest.skip("would write to this computer's password store or Claude settings")
    r = case.call(headers={"X-MarketMind": "1", "Host": "127.0.0.1:8750"})
    assert r.status_code < 500, r.text


async def test_the_days_range_is_worked_out_by_itself(tmp_path, monkeypatch):
    e = Engine(tmp_path, online=False)
    e._client = httpx.AsyncClient()
    now = okx.now_ms()
    history.store(e.market_db, "XAU-PERP", bars_until(now, count=96 * 200))
    asked, waits = [], []

    async def top_up(rest, db, symbol, *_):
        asked.append(symbol)

    async def once(_):
        waits.append(1)
        if e.ranges or len(waits) > 3:
            raise asyncio.CancelledError

    monkeypatch.setattr(history, "download", top_up)
    monkeypatch.setattr("marketmind.engine.app.asyncio.sleep", once)
    for _ in range(2):
        with pytest.raises(asyncio.CancelledError):
            await e._forecast_loop()
    assert asked == ["XAU-PERP"], "only markets with history, and only once a day"
    first = e.current_forecast("XAU-PERP", now)
    assert first and first["bars_seen"] == 0, "no candle of today is known yet"
    assert e.current_forecast("XAU-PERP", now + 86_400_000) is None, "yesterday's range is never shown as today's"
    day = e.ranges["XAU-PERP"].for_day
    e.states["XAU-PERP"].bars["15m"] = [replace(b, ts=day + n * STEP) for n, b in enumerate(random_bars(5))]
    e.states["XAU-PERP"].bars["15m"][-1] = replace(e.states["XAU-PERP"].bars["15m"][-1], closed=False)
    later = e.current_forecast("XAU-PERP", now)
    assert later["bars_seen"] == 4 and later["so_far_pct"] > 0, "a candle that is still forming does not count"
    await e.stop()


# --- the money rules, asked directly ---------------------------------------------------------------------
def test_the_ledger_refuses_what_a_caller_should_never_send(w):  # noqa: F811
    from marketmind.ledger.ledger import Kind, LedgerError, LedgerName

    book = w.e.ledger
    bad = [
        lambda: book.post(LedgerName.PAPER, Kind.DEPOSIT, D("Infinity"), 1),
        lambda: book.post(LedgerName.PAPER, Kind.DEPOSIT, D(0), 1),
        lambda: book.post(LedgerName.PAPER, Kind.FEE, D(1), 1),
        lambda: book.post(LedgerName.PAPER, Kind.BUY, D(-1), 1),
        lambda: book.invest(Kind.DEPOSIT, "BTC", D(1), D(1), D(0), 1),
        lambda: book.invest(Kind.BUY, "BTC", D(0), D(1), D(0), 1),
        lambda: book.invest(Kind.BUY, "BTC", D(1), D(1), D(-1), 1),
        lambda: book.invest(Kind.SELL, "BTC", D(1), D(1), D(0), 1),
        lambda: book.reverse(5, 1),
    ]
    for attempt in bad:
        with pytest.raises(LedgerError):
            attempt()
    deposit = book.post(LedgerName.PAPER, Kind.DEPOSIT, D(10), 1)
    book.post(LedgerName.PAPER, Kind.WITHDRAWAL, D(-5), 2)
    with pytest.raises(LedgerError, match="negative"):
        book.reverse(deposit.id, 3)
    assert book.balance(LedgerName.PAPER) == 5


def test_the_broker_needs_an_open_gate_and_closes_once(w):  # noqa: F811
    from marketmind.core.types import Setup, Side

    mid, _ = funded(w)
    e, now = w.e, w.now
    trade = e.broker.open_trades()[0]
    late = Setup("x", "DEMO-GOLD", "15m", "own_idea", Side.LONG, now, now, float(mid), float(mid) - 5, float(mid) + 9, "")
    with pytest.raises(ValueError, match="gate"):
        e.broker.open(late, e.judge(late, now + 10), e.states["DEMO-GOLD"].inst, now, 1000, {})
    e.broker.close(trade, mid, "MANUAL", now, e.states["DEMO-GOLD"].inst)
    count = len(e.ledger.entries(trade.ledger))
    with pytest.raises(ValueError, match="already closed"):
        e.broker.close(trade, mid, "MANUAL", now, e.states["DEMO-GOLD"].inst)
    assert len(e.ledger.entries(trade.ledger)) == count


def test_time_limit_reached_while_the_app_was_closed(w):  # noqa: F811
    from marketmind.core.types import Bar
    from marketmind.paper import broker

    mid, _ = funded(w)
    inst = w.e.states["DEMO-GOLD"].inst
    trade = replace(w.e.broker.open_trades()[0], expires_ts=w.now + 150_000)
    m, first = float(mid), w.now - w.now % 60_000
    bars = [Bar(first + i * 60_000, m, m + 1, m - 1, m, 1.0, closed=i < 5) for i in range(6)]
    price, reason, when = broker.check_bars(trade, bars, 60_000, inst)
    assert (reason, when) == ("TIME", first + 3 * 60_000) and price < mid
    assert broker.check_bars(trade, bars[:2], 60_000, inst) is None
