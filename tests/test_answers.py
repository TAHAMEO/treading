"""Version 5: percentages, reports, the assistant, what-if, replay, Home and the new answers for Claude."""

import csv
import io
import json
import re
import zlib
from datetime import UTC, datetime
from decimal import Decimal as D
from urllib.parse import quote

import httpx
import pytest
from fastapi.testclient import TestClient

from marketmind.api import claude_setup, mcp_server, record_views, reports
from marketmind.api.server import create_app
from marketmind.core import computer
from marketmind.core.instruments import INSTRUMENTS
from marketmind.core.pdf import Pdf, measure
from marketmind.core.types import TIMEFRAMES, Setup, Side
from marketmind.data import local_ai
from marketmind.engine import assistant, backup, forecasts, registry, today
from marketmind.engine.app import Engine
from marketmind.ledger.ledger import Kind, LedgerName
from marketmind.research import percent
from marketmind.risk.gate import CHECKS, SIZE_TEXT
from marketmind.risk.sizing import size_position
from tests.test_engine import NOW, w  # noqa: F401
from tests.test_records import DAY, H4, HOUR, crypto_signal, fill, line

HEADERS = {"X-MarketMind": "1"}


def done(net, risk=100.0, **more):
    base = {
        "costs": 1.0,
        "opened": 0,
        "closed": 1,
        "market": "Gold",
        "idea": "Smart breakout",
        "session": "London",
        "reason": "STOP",
    }
    return percent.Done(net, risk, **{**base, **more})


# --- the exact examples of the specification ---------------------------------------------------------------------
def test_six_won_three_lost_one_even():
    s = percent.summary([done(10)] * 6 + [done(-10)] * 3 + [done(0)])
    assert (s["win_rate"], s["loss_rate"], s["even_rate"]) == (60, 30, 10)


def test_sixty_percent_won_and_still_a_loss():
    s = percent.summary([done(50)] * 6 + [done(-100)] * 4)
    assert s["win_rate"] == 60 and s["expectancy"] == pytest.approx(-0.10) and s["profit_factor"] == pytest.approx(0.75)


def test_ten_percent_fall_from_eleven_thousand():
    assert percent.largest_fall([10_000, 11_000, 9_900]) == pytest.approx(10)


def test_size_of_the_worked_example():
    from dataclasses import replace

    plain = replace(
        INSTRUMENTS["XAU-PERP"], contract_size=D(1), volume_step=D(1), min_volume=D(1),
        costs=replace(INSTRUMENTS["XAU-PERP"].costs, fee_bps=D(0), slippage=D(1)),
    )  # fmt: skip
    r = size_position(D(10_000), D("0.25"), D(10), D(100), D(95), plain)
    assert (r.risk_budget, r.volume, r.loss_at_stop) == (25, 4, 24)


def test_sixty_to_sixty_six_percent_is_six_points():
    c = percent.change(60, 66)
    assert c["points"] == 6 and c["relative"] == pytest.approx(10) and percent.change(0, 5)["relative"] is None


def test_empty_and_one_sided_records_say_nothing_they_cannot_know():
    s = percent.summary([])
    assert s["trades"] == 0 and all(s[k] is None for k in ("win_rate", "profit_factor", "expectancy", "average_win"))
    s = percent.summary([done(5)] * 3)
    assert s["profit_factor"] is None and s["average_loss"] is None and s["few"] and s["losing_run"] == 0
    assert percent.largest_fall([]) is None and percent.largest_fall([0, 0]) is None
    assert percent.longest_run([-1, -1, 1, -1, -1, -1, 0, -1]) == 3
    own = percent.summary([done(5, risk=0.0), done(-5, risk=0.0)])
    assert own["expectancy"] is None and own["win_rate"] == 50


def test_a_deposit_is_never_a_win():
    assert percent.growth([("result", 100), ("flow", 1000), ("result", 210)], 1000) == pytest.approx(21)
    assert percent.growth([("flow", 1000), ("result", 100)], 0) == pytest.approx(10)
    assert percent.growth([("result", 100), ("flow", -1100)], 1000) == pytest.approx(10)
    assert percent.growth([], 0) is None and percent.growth([("flow", 50)], 0) == pytest.approx(0)


def test_parts_are_sorted_by_their_average():
    rows = percent.parts([done(-100, market="A"), done(100, market="B"), done(50, market="C")], lambda t: t.market)
    assert [r["name"] for r in rows] == ["B", "C", "A"]


# --- reports -------------------------------------------------------------------------------------------------------
def at(*parts):
    return int(datetime(*parts, tzinfo=UTC).timestamp() * 1000)


def test_periods_follow_the_calendar_of_pakistan():
    now = at(2025, 10, 15, 20, 0)  # Thursday 01:00 in Karachi
    assert reports.span("day", now)[0] == at(2025, 10, 15, 19, 0)
    assert reports.span("week", now)[0] == at(2025, 10, 12, 19, 0), "Monday 00:00 in Karachi"
    assert reports.span("month", now)[0] == at(2025, 9, 30, 19, 0)
    assert reports.span("quarter", now)[0] == at(2025, 9, 30, 19, 0)
    assert reports.span("quarter", at(2026, 1, 5, 0, 0))[0] == at(2025, 12, 31, 19, 0)
    assert reports.span("all", now) == (0, now) and reports.span("custom", now, 5, 9) == (5, 9)
    with pytest.raises(ValueError, match="before the last"):
        reports.span("custom", now, 9, 9)


NAMES = (
    "ledger,symbol,strategy,timeframe,side,volume,units,entry,stop,target,risk,opened_ts,checked_ts,expires_ts,status,"
    "reason,evidence,closed_ts,exit_reason,gross,costs"
)


def closed(w, net, costs=1, ledger="PAPER", ago=HOUR, symbol="XAU-PERP", why="STOP", risk=50):  # noqa: F811
    ts = w.now - ago
    row = (ledger, symbol, "smart_breakout", "4h", "long", "1", "1", "9", "8", "", str(risk), ts - HOUR, 1, 9, "CLOSED", "r",
           "{}", ts, why, str(D(str(net)) + costs), str(costs))  # fmt: skip
    cur = w.e.db.execute(f"INSERT INTO trades({NAMES}) VALUES ({','.join('?' * len(row))})", row)
    book, name = w.e.ledger, LedgerName(ledger)
    book.post(name, Kind.TRADE_PNL, D(str(net)) + costs, ts, "t", {"trade": cur.lastrowid})
    book.post(name, Kind.FEE, D(-costs), ts, "t", {"trade": cur.lastrowid})
    return cur.lastrowid


def test_a_report_adds_up_and_says_how_little_it_knows(w):  # noqa: F811
    w.e.ledger.post(LedgerName.PAPER, Kind.DEPOSIT, D(1000), w.now - 9 * DAY)
    for net in (30, 30, -50, 0):
        closed(w, net)
    closed(w, -10, symbol="BTC-PERP", why="MANUAL")
    closed(w, 500, ago=8 * DAY)
    r = reports.build(w.e, "PAPER", "week")
    assert (r["whole"]["trades"], r["whole"]["win_rate"], r["whole"]["loss_rate"]) == (5, 40, 40)
    assert r["whole"]["net"] == pytest.approx(0) and r["whole"]["costs"] == pytest.approx(5)
    assert r["account"]["start"] == 1500 and r["account"]["end"] == 1500 and r["account"]["flows"] == 0
    assert r["account"]["fall"] == pytest.approx(100 * 61 / 1560, abs=0.05)
    assert any("Only 5 trades" in x for x in r["missing"]) and any("closed by hand lost 10.00" in x for x in r["to_do"])
    assert {x["name"] for x in r["markets"]} == {"Gold on OKX", "Bitcoin"} or len(r["markets"]) == 2
    assert reports.build(w.e, "PAPER", "all")["whole"]["trades"] == 6
    assert "5 trades band huin: 2 jeetin, 2 haarin, 1 barabar" in " ".join(r["urdu"])
    rows = list(csv.DictReader(io.StringIO(reports.as_csv(w.e, r))))
    assert len(rows) == 5 and sum(float(x["net_usd"]) for x in rows) == pytest.approx(0)
    page = reports.as_html(r)
    assert "40.0% (2 of 5)" in page and "<script" not in page and "http" not in page and "Khulasa" in page


def test_later_deposits_do_not_make_an_old_loss_look_deeper(w):  # noqa: F811
    """A tenth is lost, the account is doubled, a tenth is lost again: 1,000 becomes 810, a fall of 19%."""
    post = w.e.ledger.post
    for i, (kind, amount) in enumerate(
        ((Kind.DEPOSIT, 1000), (Kind.TRADE_PNL, -100), (Kind.DEPOSIT, 900), (Kind.TRADE_PNL, -180), (Kind.WITHDRAWAL, -620))
    ):
        post(LedgerName.PAPER, kind, D(amount), w.now - HOUR + i)
    a = reports.build(w.e, "PAPER", "all")["account"]
    assert [v for _, v in a["curve"]] == [1000, 900, 900, 810, 810]
    assert a["fall"] == pytest.approx(19) and a["growth"] == pytest.approx(-19)
    assert (a["end"], a["flows"]) == (1000, 1280)


def finished(w, n, hours=1, right=0.5, inside=0.8):  # noqa: F811
    """Forecasts whose time is over, one after the other, with a known share right and inside."""
    db, model = w.e.db, registry.one(w.e.db, registry.CHAMPION)
    for i in range(n):
        made = w.now - w.now % HOUR - (n - i) * hours * HOUR
        forecasts.issue(db, model, "BTC-PERP", [line(made, hours)], made)
        good, near = i < n * right, i % 10 < inside * 10
        end = (101.0 if near else 103.0) if good else (99.0 if near else 97.0)
        forecasts.mark(db, "BTC-PERP", {made + hours * HOUR: end}, made + hours * HOUR + 1)


async def test_finished_forecasts_reach_the_record_the_report_and_the_assistant(w):  # noqa: F811
    w.advance(60_000)
    finished(w, 60)
    made = w.now - w.now % HOUR
    forecasts.decline(
        w.e.db, registry.one(w.e.db, registry.CHAMPION), "BTC-PERP", made, [1], "Not enough candles yet.", w.now
    )
    record = await record_views.record(w.e, "BTC-PERP")
    hour = record["horizons"][0]
    assert hour["champion"]["done"] == 60 and hour["champion"]["DECLINED"] == 1 and hour["champion"]["right"] == 0.5
    assert hour["champion"]["inside"] == pytest.approx(0.8) and hour["newest"] is None
    newest, before = hour["latest"][:2]
    assert (newest["state"], newest["came"], newest["inside"]) == ("DECLINED", None, None)
    assert (before["came"], before["inside"], before["end"]) == ("DOWN", False, 97.0)
    r = await reports.made(w.e, "PAPER", "all")
    [x] = r["forecasts"]
    assert (x["name"], x["hours"], x["done"], x["right"], x["DECLINED"]) == ("Bitcoin perpetual (OKX)", 1, 60, 0.5, 1)
    assert "<h2>Forecasts</h2>" in reports.as_html(r) and "60 (60 apart)" in reports.as_html(r)
    assert reports.as_pdf(r).startswith(b"%PDF") and not any("Too few finished" in m for m in r["missing"])
    asked = await record_views.ask(w.e, "What is the record of the forecasts?")
    assert any("50%" in x and "60" in x for x in asked["lines"]), asked["lines"]


async def test_health_says_what_runs_where_and_when(w, monkeypatch):  # noqa: F811
    async def none():
        return []

    monkeypatch.setattr(local_ai, "models", none)
    await w.e.duties._job_review(w.now)
    h = await record_views.health(w.e)
    assert {j["name"] for j in h["jobs"]} == {"backup", "check", "review", "learn"} and not h["paused"]
    assert h["reviews"] == [{"ts": w.now, "kind": "week"}] and h["local"] == [] and h["claude_ts"] is None
    assert h["computer"]["processors"] >= 1 and h["advice"] and h["records"] == str(w.e.folder)


def test_a_small_account_sees_the_smallest_risk_of_each_market(w, monkeypatch):  # noqa: F811
    monkeypatch.setattr(w.e, "system_errors", lambda _: ())
    crypto_signal(w)
    small = record_views.small_account(w.e)
    [x] = small["fits"]
    atr = w.e.analysis("BTC-PERP", "4h").context.v.atr[-1]
    assert x["name"] == "Bitcoin perpetual (OKX)" and x["risk"] == pytest.approx(2 * atr * 0.0001), "one contract of 0.0001"
    assert small["current"] is None and small["left_out"] is None


def test_an_empty_report_has_no_win_rate(w):  # noqa: F811
    r = reports.build(w.e, "CHALLENGE", "day")
    assert r["whole"]["win_rate"] is None and "no win rate" in r["missing"][0] and len(r["urdu"]) == 3
    assert b"%PDF" in reports.as_pdf(r) and "<td>-</td>" in reports.as_html(r)


def test_imported_trades_never_mix_with_paper_trades(w):  # noqa: F811
    closed(w, 30)
    w.e.db.execute("INSERT INTO own_trades VALUES ('a', 1, ?, 'XAUUSD', 'long', 1, 1, 1, NULL, -7.5)", (w.now - 5,))
    r = reports.build(w.e, "OWN", "all")
    assert r["whole"]["trades"] == 1 and r["whole"]["net"] == -7.5 and r["account"]["growth"] is None
    assert any("no planned risk" in x for x in r["missing"]) and "apni trades" in " ".join(r["urdu"])
    assert ",,," in reports.as_csv(w.e, r), "costs and risk of imported trades are unknown, not zero"


def test_names_from_outside_cannot_run_in_a_spreadsheet_or_a_page(w):  # noqa: F811
    w.e.db.execute("INSERT INTO own_trades VALUES ('a', 1, ?, '=cmd<script>', 'long', 1, 1, 1, NULL, 2)", (w.now - 5,))
    r = reports.build(w.e, "OWN", "all")
    assert "'=cmd" in reports.as_csv(w.e, r) and "<script>" not in reports.as_html(r)


def text_of(pdf):
    out = b""
    for m in re.finditer(rb"stream\n(.*?)\nendstream", pdf, re.DOTALL):
        out += zlib.decompress(m.group(1)) + b"\n"
    return out.decode("cp1252")


def test_the_pdf_is_whole_and_its_table_of_places_is_right(w):  # noqa: F811
    for i in range(40):
        closed(w, 10 if i % 2 else -10, ago=(i + 1) * HOUR)
    raw = reports.as_pdf(reports.build(w.e, "PAPER", "all"))
    start = int(re.search(rb"startxref\n(\d+)", raw).group(1))
    assert raw[start : start + 4] == b"xref" and raw.endswith(b"%%EOF\n")
    places = [int(x) for x in re.findall(rb"(\d{10}) 00000 n", raw)]
    assert all(raw[p:].startswith(f"{i} 0 obj".encode()) for i, p in enumerate(places, 1))
    text = text_of(raw)
    assert "50.0% \\(20 of 40\\)" in text and "Khulasa" in text and raw.count(b"/Type /Page ") >= 2
    p = Pdf("x")
    p.text("a (b) \\ c − – “d” … ✓ " + "word " * 400)
    body = text_of(p.done())
    assert 'a \\(b\\) \\\\ c - - "d" ... ?' in body and p.pages
    p.line_chart([1.0], 50, (0, 0, 0))
    assert measure("WW", 10) > measure("ii", 10)


# --- what to do now --------------------------------------------------------------------------------------------------
def test_every_check_has_a_next_step():
    assert {c[1] for c in CHECKS} <= set(today.NEXT), "the owner is always told what has to happen first"


def test_wait_names_its_reasons_and_the_next_condition(w):  # noqa: F811
    t = record_views.today(w.e)
    assert t["action"] == "WAIT" and "fresh signal" in t["reasons"][0] and "candle has to close" in t["next"][0]
    w.do("UPDATE_SETTINGS", changes={"kill_switch": True})
    t = record_views.today(w.e)
    assert t["reasons"][0] == "You pressed the stop switch." and "Allow new trades" in t["next"][0]


def test_a_used_up_limit_is_named_before_any_signal_comes(w):  # noqa: F811
    w.do("ADD_ENTRY", ledger="PAPER", kind="DEPOSIT", amount="10000")
    assert not any("used up" in x or "fell too far" in x for x in record_views.today(w.e)["reasons"])
    w.e.ledger.post(LedgerName.PAPER, Kind.TRADE_PNL, D(-199), w.now)
    assert not any("used up" in x for x in record_views.today(w.e)["reasons"]), "one dollar is left of 2%"
    w.e.ledger.post(LedgerName.PAPER, Kind.TRADE_PNL, D(-1), w.now)
    t = record_views.today(w.e)
    assert t["reasons"][0] == "Today's loss limit is used up." and today.NEXT["DAILY_LOSS"] in t["next"]
    w.e.ledger.post(LedgerName.PAPER, Kind.TRADE_PNL, D(-1000), w.now)
    reasons = record_views.today(w.e)["reasons"]
    assert "This week's loss limit is used up." in reasons and "The account fell too far from its best." in reasons


def test_an_allowed_setup_is_shown_with_its_past_and_what_speaks_against_it(w, monkeypatch):  # noqa: F811
    monkeypatch.setattr(w.e, "system_errors", lambda _: ())
    crypto_signal(w)
    t = record_views.today(w.e)
    [s] = t["setups"]
    assert t["action"] == "WAIT" and s["blocker"] and s["next"] and s["earned"]
    assert s["blocker"]["message"] in t["reasons"][0]
    e = s["expected"]
    assert 0.5 < e["needed"] < e["win_rate"] < 0.8 and e["low"] < e["mean_r"] < e["high"] and e["trades"] > 200
    btc = next(m for m in t["markets"] if m["symbol"] == "BTC-PERP")
    assert btc["kind"] in ("trend", "range", "breakout", "stressed", "unknown") and btc["waits"]
    assert all(x["price"] > 0 and x["away_pct"] is not None for x in btc["waits"])


def test_other_sizes_are_tried_without_changing_the_saved_one(w):  # noqa: F811
    w.do("ADD_ENTRY", ledger="PAPER", kind="DEPOSIT", amount="10000")
    r = record_views.what_if(w.e, "XAU-PERP", Side.LONG, D(3000), D(2970), D(1))
    losses = [float(c["loss"]) for c in r["cases"]]
    assert r["ok"] and losses == sorted(losses) and losses[0] <= 100 < losses[-1]
    assert float(r["day_left_after"]) == pytest.approx(200 - losses[0]) and r["saved_pct"] == "0.5"
    assert w.e.settings.risk_per_trade_pct == D("0.5") and w.e.broker.open_trades() == []
    wrong = record_views.what_if(w.e, "XAU-PERP", Side.SHORT, D(3000), D(2970), D(1))
    assert not wrong["ok"] and "wrong side" in wrong["reason"]
    w.do("ADD_ENTRY", ledger="PAPER", kind="WITHDRAWAL", amount="10000")
    empty = record_views.what_if(w.e, "XAU-PERP", Side.LONG, D(3000), D(2970), D(1))
    assert empty["reason"] == SIZE_TEXT["NO_EQUITY"], "a sentence, never a code"


def test_replay_shows_exactly_what_the_chart_showed_then(w):  # noqa: F811
    from marketmind.api import views

    fill(w, "BTC-PERP")
    before = views.chart(w.e, "BTC-PERP", "1h")
    until = before["bars"][-1][0] + HOUR
    # Three days later the newest candles are wild. The replay of the old moment must not know them.
    rows = w.e.states["BTC-PERP"].bars
    for f in rows:
        step, last = TIMEFRAMES[f], rows[f][-1]
        rows[f] += [type(last)(last.ts + (i + 1) * step, 1e5, 2e5, 1e4, 1.5e5, 9.0) for i in range(3 * DAY // step)]
    then = record_views.replay(w.e, "BTC-PERP", "1h", until)
    for key in ("bars", "lines", "events", "profile", "vwap", "state", "line_ts"):
        assert then[key][-500:] == before[key][-500:] if isinstance(then[key], list) else then[key] == before[key], key
    assert then["last"] > until > then["first"] and then["ideas"]
    assert record_views.replay(w.e, "BTC-PERP", "1h", 5)["status"] == "UNAVAILABLE"


# --- the assistant ------------------------------------------------------------------------------------------------------
@pytest.mark.parametrize(
    "question,topic",
    [("Abhi WAIT kyun hai?", "wait"), ("Is forecast ka record kya hai?", "forecast"),
     ("Meri sab se mehngi ghalti kya thi?", "mistake"), ("Agar spread double ho jaye to result kya hoga?", "costs"),
     ("Kya 20 dollar ek din mein 100 ban sakte hain?", "challenge"), ("Why wait right now?", "wait"),
     ("What is the record of the forecasts?", "forecast"), ("What was my most expensive mistake?", "mistake"),
     ("What if the spread doubles?", "costs"), ("How much risk is left?", "risk"), ("My win rate?", "results"),
     ("Any big news?", "news"), ("Tell me a joke", "help")],
)  # fmt: skip
def test_each_question_finds_its_topic_and_an_answer(w, question, topic):  # noqa: F811
    assert assistant.topic_of(question) == topic
    for language in ("en", "ur"):
        a = assistant.answer(w.e, question, language)
        assert a.topic == topic and a.lines and all(isinstance(x, str) and x for x in a.lines)


def test_the_answers_hold_the_real_numbers(w, monkeypatch):  # noqa: F811
    closed(w, -20)
    lost = closed(w, -49)
    a = assistant.answer(w.e, "expensive mistake", "en")
    assert f"Trade {lost}" in a.lines[0] and "-49.00 USD" in a.lines[0] and "inside the plan" in a.lines[0]
    closed(w, -90)
    assert "40.00 USD more than planned" in assistant.answer(w.e, "expensive mistake", "en").lines[0]
    w.e.db.execute("INSERT INTO own_trades VALUES ('a', 1, 2, 'XAUUSD', 'long', 1, 1, 1, NULL, -700)")
    assert "-700.00" in assistant.answer(w.e, "expensive mistake", "ur").lines[0]
    assert "3 closed, 0 won (0%)" in assistant.answer(w.e, "win rate", "en").lines
    a = assistant.answer(w.e, "20 dollar se 100", "en")
    assert "1825 days" in a.lines[0] and "lost all 20" in a.lines[0]
    assert "double costs" in assistant.answer(w.e, "double spread", "en").lines[1]
    fill(w)
    w.e.duties.issue_forecasts(w.now)
    assert any("3 still waiting" in x or "1 still waiting" in x for x in assistant.answer(w.e, "forecast record", "en").lines)
    monkeypatch.setattr(type(w.e.desk.news), "big", lambda _: [(w.now + 5 * HOUR, "US inflation")])
    assert "US inflation, in 5 hours" in assistant.answer(w.e, "news", "en").lines


def test_an_allowed_setup_is_never_called_a_promise(w, monkeypatch):  # noqa: F811
    best = {
        "entry": 3000.0,
        "stop": 2990.0,
        "decimals": 1,
        "strategy_name": "Smart breakout",
        "market": "Gold",
        "timeframe": "4h",
    }
    monkeypatch.setattr(assistant, "today", lambda *_: {"best": best})
    assert "not a promise" in assistant.answer(w.e, "why", "en").lines[0]
    assert "waada nahi" in assistant.answer(w.e, "why", "ur").lines[0]


@pytest.mark.parametrize(
    "text,ok",
    [("The win rate was 65.5% of 1154 trades.", True), ("It won 1,154 trades.", True), ("About 70% won.", False),
     ("You will make 100 dollars.", False), ("It went well.", True), ("", False), ("65.50 percent", True)],
)  # fmt: skip
def test_a_number_that_is_not_in_the_facts_is_caught(text, ok):
    assert local_ai.honest(text, "1,154 trades, win rate 65.5%", "how is it?") is ok


async def test_a_local_model_may_word_an_answer_and_is_checked(w, monkeypatch):  # noqa: F811
    sent = []
    reply = ["Koi trade nahi."]

    def handler(request):
        sent.append(json.loads(request.content) if request.content else request.url.path)
        if request.url.path == "/api/tags":
            return httpx.Response(200, json={"models": [{"name": "qwen2.5:1.5b", "size": 5}]})
        if reply[0] is None:
            return httpx.Response(500)
        return httpx.Response(200, json={"message": {"content": reply[0]}})

    real = httpx.AsyncClient
    monkeypatch.setattr(local_ai.httpx, "AsyncClient", lambda **k: real(transport=httpx.MockTransport(handler), timeout=5))
    assert await local_ai.models() == [{"name": "qwen2.5:1.5b", "bytes": 5}]
    assert (await record_views.ask(w.e, "why wait?"))["worded_by"] == "", "off until a model is chosen"
    assert w.do("UPDATE_SETTINGS", changes={"local_model": "qwen2.5:1.5b", "language": "ur"})["ok"]
    a = await record_views.ask(w.e, "why wait?")
    assert a["lines"] == ["Koi trade nahi."] and a["worded_by"] == "qwen2.5:1.5b" and a["cards"]
    assert "ignore it" in sent[-1]["messages"][0]["content"] and "tools" not in sent[-1]
    reply[0] = "You will win 99 of 100."
    a = await record_views.ask(w.e, "why wait?")
    assert a["worded_by"] == "" and "not in the facts" in a["note"] and "WAIT" in a["lines"][0]
    reply[0] = None
    assert "did not answer" in (await record_views.ask(w.e, "why wait?"))["note"]


async def test_without_ollama_everything_still_answers(w):  # noqa: F811
    assert isinstance(await local_ai.models(), list)
    assert local_ai.advice(8)["name"] == "qwen2.5:1.5b" and local_ai.advice(32)["name"] == "qwen2.5:7b"
    assert local_ai.advice(None)["command"].startswith("ollama pull")


def test_what_this_computer_has(tmp_path, monkeypatch):
    c = computer.look(tmp_path)
    assert c["processors"] >= 1 and c["disk_free_gb"] > 0 and (c["ram_gb"] is None or c["ram_gb"] > c["ram_free_gb"] > 0)
    monkeypatch.setattr(computer.shutil, "which", lambda _: "/nonexistent/nvidia-smi")
    assert computer.graphics() == ""
    monkeypatch.setattr(computer.Path, "read_text", lambda *_, **__: "nonsense")
    monkeypatch.setattr(computer.sys, "platform", "linux")
    assert computer.memory() is None


# --- the server ----------------------------------------------------------------------------------------------------------
@pytest.fixture(scope="module")
def client(tmp_path_factory):
    engine = Engine(tmp_path_factory.mktemp("answers"), online=False)
    with TestClient(create_app(engine), base_url="http://127.0.0.1:8750") as c:
        c.engine = engine
        yield c


@pytest.mark.parametrize(
    "path",
    ["today", "forecasts/BTC-PERP", "forecasts/DEMO-GOLD", "models", "challenge", "health", "paper/CHALLENGE",
     "report/PAPER/week", "report/OWN/all", "report/PRACTICE/custom?start=5&end=9", "replay/DEMO-GOLD/15m?until=5",
     "what-if?symbol=DEMO-GOLD&side=long&entry=3000&stop=2990&risk_pct=1",
     *(f"for-claude/{n}" for n in ("market_snapshot", "explain_setup", "forecast_history", "paper_performance",
                                   "model_comparison", "health"))],
)  # fmt: skip
def test_every_new_page_answers_with_strict_json(client, path):
    r = client.get(f"/api/{path}")
    assert r.status_code == 200, r.text
    json.loads(r.text, parse_constant=lambda x: pytest.fail(f"{x} in the output"))


@pytest.mark.parametrize(
    "path",
    ["forecasts/NOPE", "report/PAPER/year", "report/PAPER/custom?start=9&end=5", "report-file/PAPER/week.exe", "picture/5",
     "for-claude/settings", "replay/DEMO-GOLD/15m", "what-if?symbol=DEMO-GOLD&side=long&entry=nan&stop=1&risk_pct=1",
     "what-if?symbol=DEMO-GOLD&side=long&entry=10&stop=1&risk_pct=50"],
)  # fmt: skip
def test_unknown_pages_and_numbers_are_refused(client, path):
    assert client.get(f"/api/{path}").status_code in (404, 422)


def test_report_files_come_as_files(client):
    for form, start in (("pdf", b"%PDF-1.4"), ("html", b"<!doctype html>"), ("csv", b"\xef\xbb\xbfclosed_utc")):
        r = client.get(f"/api/report-file/PRACTICE/all.{form}")
        assert r.content.startswith(start) and "attachment" in r.headers["content-disposition"]


def test_a_picture_belongs_to_a_trade_and_must_be_a_picture(client):
    db = client.engine.db
    db.execute(
        f"INSERT INTO trades({NAMES}) VALUES ({','.join('?' * 21)})",
        ("PRACTICE", "DEMO-GOLD", "own", "1h", "long", *"1" * 16),
    )
    png = b"\x89PNG\r\n\x1a\n" + b"x" * 50
    assert client.post("/api/picture/1", content=png, headers=HEADERS).json() == {"ok": True}
    r = client.get("/api/picture/1")
    assert r.content == png and r.headers["content-type"] == "image/png"
    assert r.headers["x-content-type-options"] == "nosniff"
    for number, body in ((1, b"<svg onload=alert(1)>"), (1, b""), (1, png + b"x" * 4_000_000), (99, png)):
        assert client.post(f"/api/picture/{number}", content=body, headers=HEADERS).json()["ok"] is False
    assert client.post("/api/picture/1", content=png).status_code == 403
    send = {"id": "remove-pic-1", "type": "REMOVE_PICTURE", "payload": {"trade_id": 1}}
    assert client.post("/api/commands", json=send, headers=HEADERS).json()["ok"]
    assert client.get("/api/picture/1").status_code == 404
    send = {"id": "tag-trade-1", "type": "TAG_TRADE", "payload": {"trade_id": 1, "tags": ["Late", "late ", "news"]}}
    assert client.post("/api/commands", json=send, headers=HEADERS).json()["ok"]
    assert db.execute("SELECT tags FROM trades WHERE id = 1").fetchone()[0] == "late,news"
    send = {"id": "tag-trade-2", "type": "TAG_TRADE", "payload": {"trade_id": 1, "tags": ["<b>"]}}
    assert not client.post("/api/commands", json=send, headers=HEADERS).json()["ok"]


LOCK = "passwörd 123"  # pragma: allowlist secret


def test_a_copy_can_be_kept_elsewhere_and_come_back(client):
    plain = client.post("/api/backup-file", json={}, headers=HEADERS)
    assert plain.content.startswith(b"SQLite format 3") and ".db" in plain.headers["content-disposition"]
    locked = client.post("/api/backup-file", json={"password": LOCK}, headers=HEADERS)
    assert locked.content.startswith(backup.MAGIC) and ".mmbackup" in locked.headers["content-disposition"]
    assert client.post("/api/backup-file", json={"password": LOCK[:5]}, headers=HEADERS).status_code == 422
    r = client.post("/api/restore-file", content=locked.content, headers={**HEADERS, "X-Backup-Password": "wrong"})
    assert not r.json()["ok"] and not backup.note(client.engine.folder)["waiting"]
    r = client.post("/api/restore-file", content=locked.content, headers={**HEADERS, "X-Backup-Password": quote(LOCK)})
    assert r.json()["ok"] and backup.note(client.engine.folder)["waiting"]
    assert not client.post("/api/restore-file", content=b"no", headers=HEADERS).json()["ok"]


def test_a_question_over_the_line(client):
    r = client.post("/api/ask", json={"question": "Abhi WAIT kyun hai?"}, headers=HEADERS).json()
    assert r["topic"] == "wait" and r["cards"] and len(r["examples"]) == 5 and r["shared"] == "Nothing left this computer."
    assert client.post("/api/ask", json={"question": "x" * 301}, headers=HEADERS).status_code == 422
    assert client.post("/api/ask", json={"question": "x"}).status_code == 403


# --- Claude ----------------------------------------------------------------------------------------------------------------
async def test_the_new_answers_for_claude_say_when_where_and_how_many(client, monkeypatch):
    def through(url, **kw):
        assert kw["headers"] == {"x-marketmind-reader": "claude"}
        return client.get(url.replace("http://127.0.0.1:8750", ""), headers=kw["headers"])

    monkeypatch.setattr(mcp_server.httpx, "get", through)
    client.engine.claude_ts = None
    server = mcp_server.build()
    tools = {t.name: t for t in await server.list_tools()}
    wanted = {"market_snapshot", "explain_setup", "forecast_history", "paper_performance", "model_comparison", "health"}
    assert wanted | {"get_challenge", "get_risk", "get_news", "get_my_trades"} <= set(tools)
    assert all(t.annotations.read_only_hint for n, t in tools.items() if n != "connect")
    for name in wanted:
        args = {"symbol": "BTC-PERP"} if name in ("explain_setup", "forecast_history") else {}
        r = await server.call_tool(name, args)
        body = json.loads(r.content[0].text)
        assert {"as_of", "source", "run_id", "units", "sample", "limitations", "freshness", "data"} == set(body), name
        assert len(r.content[0].text) < 60_000, name
    assert client.engine.claude_ts is not None
    r = json.loads((await server.call_tool("get_challenge", {})).content[0].text)
    assert r["measured"]["plans"] and "curve" not in r["paper"]


def test_disconnecting_claude_takes_out_only_this_app(tmp_path, monkeypatch):
    path = tmp_path / "claude_desktop_config.json"
    path.write_text(json.dumps({"mcpServers": {"other": {"command": "x"}}, "theme": "dark"}))
    monkeypatch.setattr(claude_setup, "config_files", lambda: [path])
    assert claude_setup.connect()["ok"] and claude_setup.status()["connected"]
    assert claude_setup.disconnect()["ok"] and not claude_setup.status()["connected"]
    assert json.loads(path.read_text()) == {"mcpServers": {"other": {"command": "x"}}, "theme": "dark"}
    assert claude_setup.disconnect()["ok"]
    path.write_text("{broken")
    assert not claude_setup.disconnect()["ok"] and path.read_text() == "{broken"


# --- two trades at the same moment ------------------------------------------------------------------------------------------
def test_two_signals_can_never_share_the_last_of_the_budget(w, monkeypatch):  # noqa: F811
    w.do("ADD_ENTRY", ledger="PRACTICE", kind="DEPOSIT", amount="10000")
    w.do("UPDATE_SETTINGS", changes={"auto_paper": True, "max_open_risk_pct": "0.6"})
    w.price("DEMO-GOLD", 3000)
    for name, idea in (("a", "smart_breakout"), ("b", "trend_follow")):
        w.e.setups[name] = Setup(name, "DEMO-GOLD", "4h", idea, Side.LONG, w.now, w.now + H4, 3000.0, 2980.0, None, "x", 3.0)
    for _ in range(3):
        w.e._auto_trade(w.now)
    assert len(w.e.broker.open_trades()) == 1
    second = w.do("TAKE_SETUP", setup_id="b")
    assert not second["ok"] and "open risk would be" in second["error"].lower()
    assert w.e.account(LedgerName.PRACTICE, w.now)["open_risk"] <= 60


def test_now_is_wednesday():
    assert datetime.fromtimestamp(NOW / 1000, UTC).weekday() == 2
