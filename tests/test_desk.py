"""News, predictions, risk, other platforms and the owner's own trades."""

import hashlib
import hmac
import json
import re
from dataclasses import replace
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace

import httpx
import keyring.errors
import numpy as np
import pytest
from fastapi.testclient import TestClient

from marketmind.api.server import create_app
from marketmind.core.clock import now_ms
from marketmind.core.instruments import INSTRUMENTS
from marketmind.core.settings import Settings
from marketmind.core.types import TIMEFRAMES, Quote, Side
from marketmind.data import binance, mt5_readonly
from marketmind.engine import plan
from marketmind.engine.app import Engine
from marketmind.engine.desk import Desk
from marketmind.features import trees
from marketmind.features.volatility import to_series
from marketmind.ledger.ledger import LedgerName
from marketmind.news import feeds, tone
from marketmind.research import journal, prediction
from marketmind.risk import report
from marketmind.risk.gate import evaluate
from marketmind.strategy import high_win
from marketmind.strategy.score import FRAMES
from tests.helpers import random_bars
from tests.test_data import FakeTerminal, mt5
from tests.test_money import WED, good_input

HEADERS = {"X-MarketMind": "1"}
HOUR, DAY = 3_600_000, 86_400_000


# --- frozen models ------------------------------------------------------------------------------------
@pytest.mark.parametrize("family", ["brk", "dip"])
def test_the_scorer_answers_as_the_trained_one_did(family):
    """The answers come from the training programs, sklearn and LightGBM, for 12 real signals of each kind."""
    kept = json.loads(Path(__file__).with_name("frozen_scorer.json").read_text())[family]
    rows = np.array([[np.nan if x is None else x for x in r] for r in kept["rows"]])
    assert np.allclose(trees.chance(high_win.model()[family]["trees"], rows), kept["trees"], atol=1e-7)
    assert np.allclose(high_win.by_logistic(family, rows), kept["logistic"], atol=1e-7)


def test_one_small_tree_by_hand():
    """Is the number at most 2? Then +1, or else -1. Unknown goes right."""
    t = trees.unpack(
        {"root": [0], "feature": [0, -1, -1], "threshold": [2.0, 0, 0], "left": [1, -1, -1], "right": [2, -1, -1],
         "missing_left": [0, 0, 0], "value": [0, 1.0, -1.0]}
    )  # fmt: skip
    got = trees.chance(t, np.array([[2.0], [2.1], [np.nan]]))
    up = 1 / (1 + np.exp(-1))
    assert np.allclose(got, [up, 1 - up, 1 - up])


def frames_from(rows):
    """All candle lengths of one made-up market, built from its 30-minute candles."""
    out = {}
    for name in {*FRAMES, "1h"}:
        n = TIMEFRAMES[name] // 1_800_000
        first = next(i for i, b in enumerate(rows) if b.ts % TIMEFRAMES[name] == 0)
        kept = [rows[i : i + n] for i in range(first, len(rows) - n + 1, n)]
        out[name] = to_series(
            [type(g[0])(g[0].ts, g[0].open, max(b.high for b in g), min(b.low for b in g), g[-1].close, 1.0) for g in kept]
        )
    return out


@pytest.fixture(scope="module")
def frames():
    return frames_from(random_bars(9000, 5, step=1_800_000))


def test_a_prediction_never_changes_when_later_candles_arrive(frames):
    s = frames["1h"]
    cut = int(s.ts[1500]) + HOUR
    early = {k: x.cut(int(np.searchsorted(x.ts + TIMEFRAMES[k], cut, side="right"))) for k, x in frames.items()}
    then = prediction.predict(early["1h"], early, "BTC")
    now = prediction.predict(s, frames, "BTC")
    assert then and now and then["made_ts"] == cut
    rows = prediction._rows(s, frames, prediction.usual_size(s.close))
    for h in then["horizons"]:
        assert h["low"] < h["half_low"] < h["half_high"] < h["high"]
        assert h["until"] == cut + h["hours"] * HOUR
        if h["up"] is not None:
            later = trees.chance(prediction.model()["horizons"][str(h["hours"])]["up"], rows)[1500]
            assert h["up"] == pytest.approx(later, abs=1e-12)


def test_its_record_is_counted_right(frames):
    s = frames["1h"]
    for h in prediction.predict(s, frames, "ETH")["horizons"]:
        for x in h["live"]["last"]:
            k = int(np.searchsorted(s.ts, x["ts"] - HOUR))
            end = s.close[np.searchsorted(s.ts, x["ts"] - HOUR + h["hours"] * HOUR)]
            assert x["price"] == s.close[k] and x["end"] == pytest.approx(end)
            assert x["inside"] == (x["low"] <= end <= x["high"])
            assert x["right"] is None if h["up"] is None else x["right"] == ((x["up"] > 0.5) == (end > x["price"]))
        gaps = np.diff([x["ts"] for x in h["live"]["last"]])
        assert (gaps >= h["hours"] * HOUR).all(), "two guesses never share the same hours"


def test_random_prices_cannot_be_predicted(frames):
    """On made-up prices a direction that looks good would mean that the code peeks at the future."""
    one = prediction.predict(frames["1h"], frames, "BTC")["horizons"][0]["live"]
    assert one["moments"] > 4000 and 0.46 < one["right"] < 0.54


def test_too_few_candles_give_no_prediction(frames):
    assert prediction.predict(frames["1h"].cut(200), frames, "gold") is None
    assert prediction.predict(frames["1h"], {}, "gold") is None


# --- reading headlines -----------------------------------------------------------------------------------
@pytest.mark.parametrize(
    "text,market,side",
    [
        ("Gold rises as dollar falls", tone.GOLD, 1),
        ("Gold slips from record high on firmer dollar", tone.GOLD, -1),
        ("Gold steady while stocks tumble", tone.GOLD, 0),
        ("Bitcoin plunges below $60,000", tone.COIN, -1),
        ("Ethereum jumps after ETF approval", tone.COIN, 1),
        ("Dollar climbs, gold waits for Fed", tone.GOLD, -1),
        ("Golden Gate bridge rises again", tone.GOLD, 0),
        ("War in the region escalates; bullion in focus", tone.GOLD, 1),
        ("Strong jobs data is another headwind for gold", tone.GOLD, -1),
        ("Slower growth is a tailwind for bullion", tone.GOLD, 1),
    ],
)
def test_what_a_headline_says(text, market, side):
    assert tone.read(text).tone(market) == side


def test_guesses_are_marked_and_left_out_of_the_count():
    assert tone.read("Gold could rise to $6,000, says bank").guess
    titles = ("Gold could rise to $6,000", "Gold falls", "Gold drops", "Bullion slides", "Gold tumbles", "Gold slips")
    rows = [feeds.told(feeds.Headline(WED - HOUR, t, "x", "https://x", tone.GOLD)) for t in titles]
    found = feeds.summary(rows, WED)
    assert (found["headlines"], found["up"], found["down"], found["word"]) == (5, 0, 5, "DOWN")
    assert feeds.summary(rows, WED + 2 * DAY)["word"] == "UNKNOWN"


# --- the feeds -------------------------------------------------------------------------------------------
def calendar(at, **more):
    when = datetime.fromtimestamp(at / 1000, UTC).astimezone(tz=None).isoformat()
    return {"title": "CPI m/m", "country": "USD", "date": when, "impact": "High", "forecast": "0.3%", "previous": "", **more}


def rss(*items):
    body = "".join(
        f"<item><title>{t}</title><link>{link}</link><pubDate>{d}</pubDate><source>Paper</source></item>"
        for t, link, d in items
    )
    return f"<rss><channel>{body}</channel></rss>".encode()


def test_the_calendar_is_read_and_goes_out_of_date():
    news = feeds.News(events=feeds.parse_calendar(json.dumps([calendar(WED + HOUR), calendar(WED, impact="Low")]).encode()))
    news.events_ts = WED
    assert news.big() == [(WED + HOUR, "CPI m/m")], "only big news from the US"
    assert news.covers(WED + feeds.FRESH_MS) and not news.covers(WED + feeds.FRESH_MS + 1)
    assert not news.covers(WED - 1), "a calendar from the future means the clock changed"
    news.events_ts = WED + 9 * DAY
    assert not news.covers(WED + 9 * DAY), "last week's calendar says nothing about today"
    assert not feeds.News().covers(WED)


@pytest.mark.parametrize(
    "body", [b"[]", b"{}", b"<html>", b'[{"title":"x","date":"2025-10-15T10:00:00"}]', b'[{"title":"x"}]']
)
def test_a_broken_calendar_is_refused(body):
    with pytest.raises((ValueError, KeyError)):
        feeds.parse_calendar(body)


def test_headlines_from_outside_cannot_do_harm():
    date = "Wed, 15 Oct 2025 12:00:00 GMT"
    bomb = b'<!DOCTYPE x [<!ENTITY a "aaaa">]><rss><channel/></rss>'
    with pytest.raises(ValueError):
        feeds.parse_rss(bomb, tone.GOLD)
    got = feeds.parse_rss(
        rss(("Gold\u202e rises\x85 - Paper", "https://a.b/c", date), ("Gold falls", "javascript:alert(1)", date),
            ("Gold", "https://a", "yesterday"), ("&lt;script&gt;gold", "https://a", date)),
        tone.GOLD,
    )  # fmt: skip
    assert [h.title for h in got] == ["Gold rises", "<script>gold"], "text only; the screen shows it as text"
    assert got[0].ts == 1_760_529_600_000


async def test_the_desk_reads_everything_and_says_what_failed(monkeypatch):
    now = 1_760_529_600_000
    date = "Wed, 15 Oct 2025 11:00:00 GMT"
    asked = []

    def answer(r: httpx.Request) -> httpx.Response:
        asked.append(str(r.url))
        if "faireconomy" in r.url.host:
            return httpx.Response(200, content=json.dumps([calendar(now + HOUR)]).encode())
        if "alternative.me" in r.url.host:
            return httpx.Response(500)
        if "cointelegraph" in r.url.host:
            return httpx.Response(503)
        what = "Gold" if "gold" in str(r.url) else "Bitcoin"
        rows = [
            (f"{what} rises on rate cut hopes", "https://x/1", date),
            (f"{what} rises on rate cut hopes", "https://x/2", date),
        ]
        return httpx.Response(200, content=rss(*rows, ("Silver price on 15 October", "https://x/3", date)))

    async def stop(_):
        raise InterruptedError

    monkeypatch.setattr("marketmind.engine.desk.now_ms", lambda: now)
    monkeypatch.setattr("marketmind.engine.desk.asyncio.sleep", stop)
    desk = Desk()
    async with httpx.AsyncClient(transport=httpx.MockTransport(answer)) as client:
        with pytest.raises(InterruptedError):
            await desk.read_news(client, lambda: False)
        assert not asked, "switched off means nothing is asked"
        with pytest.raises(InterruptedError):
            await desk.read_news(client, lambda: True)
    assert desk.news.covers(now) and list(desk.news.errors) == ["mood"]
    assert {m: len(x) for m, x in desk.news.headlines.items()} == {"gold": 1, "crypto": 1}, "the same story counts once"


def test_big_news_from_the_calendar_stops_a_trade():
    unchecked = Settings(news_checked_day="")
    assert evaluate(good_input(settings=unchecked)).primary.code == "NEWS_CHECKED"
    assert evaluate(good_input(settings=unchecked, calendar_read=True)).primary is None
    near = replace(good_input(settings=unchecked, calendar_read=True), events=((WED + 20 * 60_000, "CPI m/m"),))
    assert evaluate(near).primary.code == "NEWS_WINDOW"


# --- risk --------------------------------------------------------------------------------------------------
def test_losing_runs_against_plain_simulation():
    rng = np.random.default_rng(3)
    for win, length in ((0.72, 4), (0.35, 10)):
        lost = rng.random((40_000, 100)) >= win
        run, hit = np.zeros(40_000), np.zeros(40_000, dtype=bool)
        for k in range(100):
            run = np.where(lost[:, k], run + 1, 0)
            hit |= run >= length
        assert report.run_odds(win, length, 100) == pytest.approx(hit.mean(), abs=0.01)
    assert report.run_odds(0.5, 1, 1) == 0.5 and report.run_odds(0.5, 3, 2) == 0


def position(market="A", long=True, units=2.0, price=100.0):
    return report.Position(market, market, long, units, price, 95.0, 10.0)


def test_price_jumps_and_links():
    bars = random_bars(900, 2, step=HOUR)
    a = to_series(bars)
    b = to_series([type(x)(x.ts, 1e6 / x.open, 1e6 / x.low, 1e6 / x.high, 1e6 / x.close, 1.0) for x in bars])
    assert report.moves_together({"A": a, "B": a})[0]["link"] == pytest.approx(1)
    assert report.moves_together({"A": a, "B": b})[0]["link"] == pytest.approx(-1)
    assert report.moves_together({"A": a, "B": a.cut(50)}) == []
    assert [g["loss"] for g in report.gaps([position(), position("B", False)], 1000)] == [4, 12, 20, 40]
    both = report.bad_day([position("A"), position("B", False)], {"A": a, "B": a})
    assert both == pytest.approx(0, abs=1e-9), "equal and opposite trades in one market cancel"
    one = report.bad_day([position()], {"A": a})
    moves = np.sort(2 * 100 * (a.close[24:] / a.close[:-24] - 1))
    assert one == pytest.approx(-np.quantile(moves, 0.05)) and (moves < -one).mean() == pytest.approx(0.05, abs=0.002)
    assert report.bad_day([position("C")], {"A": a}) is None, "unknown is not zero"


def test_the_win_rate_an_idea_needs():
    for idea in plan.long_check()["ideas"].values():
        n = report.needs(idea["all"])
        assert (n["win_rate"] > n["needed"]) == (idea["all"]["mean_r"] > 0), "both ways of asking agree"


# --- own trades ----------------------------------------------------------------------------------------------
EXNESS = (
    "ticket,opening_time_utc,closing_time_utc,type,lots,symbol,opening_price,closing_price,stop_loss,take_profit,"
    "commission_usd,swap_usd,profit_usd"
    + """
1,2025-10-01T10:00:00.000000,2025-10-01T11:00:00.000000,buy,0.10,XAUUSDm,3800.00,3810.00,3790.00,0,-0.70,-0.10,100.00
2,2025-10-01T12:00:00.000000,2025-10-01T12:30:00.000000,sell,0.10,XAUUSDm,3800.00,3805.00,,0,-0.70,0,-50.00
3,2025-10-01T12:00:00.000000,,sell,0.10,XAUUSDm,3800.00,,,0,0,0,
"""
)
BINANCE = """Date(UTC),Symbol,Side,Price,Quantity,Amount,Fee,Realized Profit
2025-10-02 08:00:00,BTCUSDT,BUY,120000,0.01,1200,0.6 USDT,0
2025-10-02 09:00:00,BTCUSDT,SELL,121000,0.01,1210,0.6 USDT,10 USDT
"""
MT5_REPORT = """<html><table><tr><td colspan="13">Positions</td></tr><tr><td>Time</td><td>Position</td><td>Symbol</td>
<td>Type</td><td class="hidden" colspan="8"></td><td>Volume</td><td>Price</td><td>S / L</td><td>T / P</td><td>Time</td>
<td>Price</td><td>Commission</td>
<td>Swap</td><td>Profit</td></tr><tr><td>2025.10.01 10:00:00</td><td>1</td><td>XAUUSDm</td><td>buy</td>
<td class="hidden" colspan="8"></td><td>0.1</td><td>3 800.00</td><td>3 790.00</td><td></td><td>2025.10.01 11:00:00</td>
<td>3 810.00</td><td>-0.70</td><td>-0.10</td><td>1 100.00</td></tr><tr><td colspan="13">Orders</td></tr></table></html>"""


def test_an_exness_file():
    rows, left_out = journal.parse(EXNESS.encode())
    assert [round(t.net, 2) for t in rows] == [99.2, -50.7] and left_out == 1
    first = rows[0]
    assert (first.symbol, first.side, first.entry, first.exit, first.stop) == ("XAUUSDM", "long", 3800, 3810, 3790)
    assert first.closed - first.opened == HOUR and rows[1].stop is None


def test_a_binance_file():
    rows, left_out = journal.parse(BINANCE.encode())
    assert len(rows) == 1 and left_out == 0, "the opening fill is no finished trade"
    assert rows[0].net == pytest.approx(9.4) and rows[0].side == "long" and rows[0].exit == 121000


@pytest.mark.parametrize("code", ["utf-8", "utf-16"])
def test_an_mt5_report(code):
    rows, _ = journal.parse(MT5_REPORT.encode(code))
    assert len(rows) == 1 and rows[0].net == pytest.approx(1099.2) and rows[0].exit == 3810 and rows[0].entry == 3800


def test_marketminds_own_export_and_other_marks():
    text = "symbol;side;opened;closed;net_profit\nEURUSD;short;2025-10-01 10:00;2025-10-01 11:00;-12,50\n"
    rows, _ = journal.parse(text.encode())
    assert rows[0].net == -12.5 and rows[0].side == "short"


@pytest.mark.parametrize("body", [b"", b"hello", b"a,b\n1,2\n", b"\xff\xfe\x00", b"PK\x03\x04" + bytes(200)])
def test_other_files_are_refused_with_words(body):
    with pytest.raises(ValueError, match="No finished trades"):
        journal.parse(body)


def own(nets, **more):
    first = 1_760_000_000_000
    return [
        journal.OwnTrade(
            first + i * DAY, first + i * DAY + HOUR, more.get("symbol", "X"), "long", 1, 1, 1, more.get("stop"), n
        )
        for i, n in enumerate(nets)
    ]


def test_the_review_adds_up():
    r = journal.review(own([10, -20, 10, 10, -20, -20, 10, 10, 10, 10]))
    assert (r["trades"], r["wins"], r["total"], r["losing_run"], r["biggest_fall"]) == (10, 7, 10, 2, 40)
    assert r["profit_factor"] == pytest.approx(70 / 60) and r["needed_win_rate"] == pytest.approx(2 / 3)
    assert r["win_rate_low"] < 0.7 < r["win_rate_high"] and sum(d["trades"] for d in r["days"]) == 10
    assert any("Only 10 trades" in x["text"] for x in r["lessons"])


def test_the_lessons_name_the_habit():
    often = [5] * 7 + [-30] * 3
    told = " ".join(x["text"] for x in journal.review(own(often * 4))["lessons"])
    assert "win often and still lose" in told
    start = 1_760_000_000_000
    rush = [
        journal.OwnTrade(start + i * 600_000, start + i * 600_000 + 300_000, "X", "long", 1, 1, 1, 0.5, -1.0 - i % 2)
        for i in range(40)
    ]
    told = " ".join(x["text"] for x in journal.review(rush)["lessons"])
    assert "within 15 minutes after a loss" in told


# --- Binance ----------------------------------------------------------------------------------------------------
RIGHTS = {"ipRestrict": False, "createTime": 1, "enableReading": True, "enableWithdrawals": False,
          "enableInternalTransfer": False,
          "enableMargin": False, "enableFutures": False, "permitsUniversalTransfer": False, "enableVanillaOptions": False,
          "enableFixApiTrade": False, "enableFixReadOnly": True, "enableSpotAndMarginTrading": False,
          "enablePortfolioMarginTrading": False}  # fmt: skip


def exchange(rights, asked=None, futures=200):
    def answer(r: httpx.Request) -> httpx.Response:
        if asked is not None:
            asked.append(r)
        path = r.url.path
        if path == "/sapi/v1/account/apiRestrictions":
            return httpx.Response(200, json=rights)
        if path == "/api/v3/account":
            return httpx.Response(200, json={"balances": [{"asset": "BTC", "free": "0.5", "locked": "0"}]})
        if futures != 200:
            return httpx.Response(futures, json={"code": -2015, "msg": "no"})
        if path == "/fapi/v3/positionRisk":
            row = {"symbol": "BTCUSDT", "entryPrice": "100", "markPrice": "90", "liquidationPrice": "150"}
            return httpx.Response(
                200, json=[{**row, "positionAmt": "-0.2", "unRealizedProfit": "2"}, {**row, "positionAmt": "0"}]
            )
        return httpx.Response(200, json=[
            {"time": 1, "symbol": "BTCUSDT", "incomeType": "REALIZED_PNL", "income": "5", "asset": "USDT"},
            {"time": 1, "symbol": "", "incomeType": "TRANSFER", "income": "99", "asset": "USDT"},
        ])  # fmt: skip

    return httpx.AsyncClient(transport=httpx.MockTransport(answer))


async def test_a_read_only_key_shows_the_account():
    asked = []
    account = await binance.Reader(exchange(RIGHTS, asked), "k" * 20, "s" * 20).read()
    assert account.balances == [{"asset": "BTC", "free": 0.5, "locked": 0.0}]
    assert [(p["side"], p["size"], p["result"]) for p in account.positions] == [("short", 0.2, 2.0)]
    assert [r["amount"] for r in account.results] == [5.0], "money moved in or out is no result"
    for r in asked:
        query, _, signature = str(r.url.query, "ascii").rpartition("&signature=")
        assert r.method == "GET" and r.headers["X-MBX-APIKEY"] == "k" * 20 and "s" * 20 not in str(r.url)
        assert hmac.new(b"s" * 20, query.encode(), hashlib.sha256).hexdigest() == signature


@pytest.mark.parametrize("extra", [k for k, v in RIGHTS.items() if v is False and k != "ipRestrict"] + ["enableSomethingNew"])
async def test_a_key_that_can_do_more_than_read_is_refused(extra):
    asked = []
    with pytest.raises(binance.BinanceError, match=extra):
        await binance.Reader(exchange({**RIGHTS, extra: True}, asked), "k" * 20, "s" * 20).read()
    assert len(asked) == 1, "nothing else is asked with such a key"


async def test_problems_with_binance_are_explained():
    account = await binance.Reader(exchange(RIGHTS, futures=401), "k" * 20, "s" * 20).read()
    assert account.balances and "Futures could not be read" in account.notes[0]

    def lost(_):
        raise httpx.ConnectError("https://api.binance.com/?signature=abc")

    for handler, words in (
        (lost, "could not be reached"),
        (lambda _: httpx.Response(451, json={}), "country"),
        (lambda _: httpx.Response(200, text="<html>"), "cannot be read"),
        (lambda _: httpx.Response(400, json={"code": -1021}), "clock"),
        (lambda _: httpx.Response(200, json={"enableReading": False}), "may not read"),
    ):
        client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
        with pytest.raises(binance.BinanceError, match=words) as caught:
            await binance.Reader(client, "k" * 20, "s" * 20).read()
        assert "signature" not in str(caught.value)


def test_binance_code_can_only_read():
    text = Path(binance.__file__).read_text()
    assert not re.search(r"\.(post|put|delete|patch|request|send)\(", text) and "/order" not in text


async def test_prices_from_binance():
    def answer(r):
        assert json.loads(r.url.params["symbols"]) == ["BTCUSDT", "ETHUSDT", "PAXGUSDT"]
        return httpx.Response(200, json=[{"symbol": "BTCUSDT", "bidPrice": "10", "askPrice": "11"}])

    assert await binance.prices(httpx.AsyncClient(transport=httpx.MockTransport(answer))) == {"BTC-PERP": (10.0, 11.0)}


# --- MT5 and Exness ----------------------------------------------------------------------------------------------
@pytest.mark.parametrize(
    "names,found",
    [(["XAUUSDm", "XAUUSDc"], "XAUUSDc"), (["XAUUSD.raw"], "XAUUSD.raw"), (["XAUUSDm", "XAUUSD"], "XAUUSD"),
     (["XAUEUR", "MXAUUSD", "XAUUSDmicrolot"], None), ([], None)],
)  # fmt: skip
def test_the_brokers_name_for_gold_is_found(names, found):
    assert mt5_readonly.same_market("XAUUSD", names) == found


def deal(position, entry, kind, at, **more):
    base = {"volume": 0.1, "price": 100.0, "profit": 0.0, "commission": -0.5, "swap": 0.0, "fee": 0.0, "symbol": "XAUUSDm"}
    return SimpleNamespace(position_id=position, entry=entry, type=kind, time_msc=at, **{**base, **more})


def test_finished_trades_from_mt5_deals():
    deals = [
        deal(0, 0, 2, 1000, profit=500.0),
        deal(1, 0, 1, 2000, volume=0.2),
        deal(1, 1, 0, 9000, price=90.0, profit=10.0),
        deal(1, 1, 0, 8000, price=80.0, profit=20.0, swap=-1.0),
        deal(2, 0, 0, 3000),
    ]
    (t,) = mt5_readonly.finished(deals, 1000)
    assert (t.opened, t.closed, t.side, t.size, t.exit) == (1000, 8000, "short", 0.2, 85.0)
    assert t.net == pytest.approx(10 + 20 - 1 - 1.5), "every cost counts, and the open trade and the deposit do not"


def test_an_exness_account_connects_with_its_own_name(monkeypatch):
    t = FakeTerminal(symbol=True)
    t.others = (SimpleNamespace(name="XAUUSDm"),)
    real = t.symbol_info
    t.symbol_info = lambda name: real(name) if name == "XAUUSDm" else None
    t.positions = (
        SimpleNamespace(
            symbol="XAUUSDm", type=1, volume=0.1, price_open=3000, price_current=2990, sl=0.0, profit=100, swap=-1
        ),
    )
    feed, state = mt5(monkeypatch, t)
    feed.connect()
    feed.read_account()
    assert feed.symbol == "XAUUSDm" and state.account["positions"][0]["side"] == "short"
    assert "Somebody" not in str(state.account), "the owner's name stays in MT5"


# --- through the app ------------------------------------------------------------------------------------------------
@pytest.fixture(scope="module")
def client(tmp_path_factory):
    engine = Engine(tmp_path_factory.mktemp("desk"), online=False)
    with TestClient(create_app(engine), base_url="http://127.0.0.1:8750") as c:
        c.engine = engine
        yield c


@pytest.mark.parametrize("path", ["news", "prediction/DEMO-GOLD", "prediction/BTC-PERP", "risk/PAPER", "risk/PRACTICE",
                                  "connections", "journal", "expect/high_win_rate?risk_pct=0.5"])  # fmt: skip
def test_every_new_page_answers(client, path):
    r = client.get(f"/api/{path}")
    assert r.status_code == 200, r.text
    json.loads(r.text, parse_constant=lambda x: pytest.fail(f"{x} in the output"))


def test_own_trades_are_kept_once_and_can_be_removed(client):
    send = lambda body: client.post("/api/journal", content=body, headers=HEADERS).json()  # noqa: E731
    assert send(EXNESS.encode()) == {"ok": True, "found": 2, "added": 2, "left_out": 1}
    assert send(EXNESS.encode())["added"] == 0
    assert client.get("/api/journal").json()["review"]["trades"] == 2
    assert "No finished trades" in send(b"x")["error"] and "too big" in send(b"x" * 20_000_001)["error"]
    gone = client.post("/api/commands", json={"id": "desk-forget-1", "type": "FORGET_TRADES", "payload": {}}, headers=HEADERS)
    assert gone.json() == {"ok": True, "removed": 2} and client.get("/api/journal").json()["review"] is None


def test_the_binance_key_never_comes_back(client, monkeypatch, caplog):
    kept = {}
    monkeypatch.setattr(binance.keyring, "set_password", lambda s, u, p: kept.update({(s, u): p}))
    monkeypatch.setattr(binance.keyring, "get_password", lambda s, u: kept.get((s, u)))
    monkeypatch.setattr(binance.keyring, "delete_password", lambda s, u: kept.pop((s, u)))
    key, secret = "K" * 64, "Z" * 64
    assert client.post("/api/binance-key", json={"key": key, "secret": secret}, headers=HEADERS).json() == {"ok": True}
    assert binance.saved_key() == (key, secret)
    for path in ("connections", "diagnostics", "debug-bundle", "overview"):
        assert secret.encode() not in client.get(f"/api/{path}").content
    bad = client.post("/api/binance-key", json={"key": key, "secret": secret + "!"}, headers=HEADERS)
    assert bad.status_code == 422
    assert client.post("/api/binance-key/forget", headers=HEADERS).json() == {"ok": True} and binance.saved_key() is None
    assert secret not in caplog.text


def send(client, kind, payload):
    send.n += 1
    r = client.post("/api/commands", json={"id": f"desk-test-{send.n}", "type": kind, "payload": payload}, headers=HEADERS)
    assert r.json()["ok"], r.text


send.n = 0


def test_risk_counts_an_open_trade(client):
    before = client.get("/api/risk/PRACTICE").json()
    assert before["positions"] == [] and before["stake"] == 0
    assert set(before["ideas"]) == set(plan.long_check()["ideas"])
    send(client, "ADD_ENTRY", {"ledger": "PRACTICE", "kind": "DEPOSIT", "amount": "10000"})
    bid = float(client.engine.states["DEMO-GOLD"].quote.bid)
    idea = {"symbol": "DEMO-GOLD", "side": "long", "stop": f"{bid - 20:.1f}", "target": f"{bid + 60:.1f}"}
    send(client, "OPEN_OWN_TRADE", idea)
    after = client.get("/api/risk/PRACTICE").json()
    (trade,) = client.engine.broker.open_trades(LedgerName.PRACTICE)
    (p,) = after["positions"]
    assert p["at_stop"] == pytest.approx(float(trade.open_risk)) and 0 < p["share"] <= 0.0051
    limits = {x["name"]: x for x in after["limits"]}
    assert float(limits["Open trades"]["used"]) == pytest.approx(float(trade.open_risk))
    assert float(limits["Seven days"]["limit"]) == 500 and float(limits["Today"]["limit"]) == 200
    assert after["worth"] == pytest.approx(float(trade.units) * bid, rel=0.01)
    assert client.get("/api/risk/PAPER").json()["positions"] == [], "the other account is not touched"
    send(client, "CLOSE_TRADE", {"trade_id": trade.id})


# --- the Binance part of the desk, and what the screens are told ----------------------------------------------
async def test_the_desk_looks_at_binance_and_again_when_a_key_is_saved(monkeypatch):
    desk, looks, naps = Desk(), [], []

    async def prices(_):
        if len(naps) == 1:
            raise httpx.ConnectError("no line")
        return {"BTC-PERP": (1.0, 2.0)}

    async def account(_):
        looks.append(len(naps))

    async def nap(waiting, seconds):
        waiting.close()
        naps.append(seconds)
        if len(naps) == 2:
            assert "ConnectError" in desk.prices_error and desk.prices, "old prices stay, and the screen says they are old"
            desk.look_again()
        if len(naps) == 3:
            raise InterruptedError
        raise TimeoutError

    monkeypatch.setattr(binance, "prices", prices)
    monkeypatch.setattr(desk, "read_account", account)
    monkeypatch.setattr("marketmind.engine.desk.asyncio.wait_for", nap)
    with pytest.raises(InterruptedError):
        await desk.read_binance(httpx.AsyncClient())
    assert looks == [0, 2] and desk.prices_error == "" and desk.prices_ts > 0


async def test_every_state_of_the_account_is_told(monkeypatch):
    desk, net = Desk(), exchange(RIGHTS)

    def broken():
        raise keyring.errors.KeyringError("locked")

    monkeypatch.setattr(binance, "saved_key", broken)
    await desk.read_account(net)
    assert not desk.has_key and desk.account is None
    monkeypatch.setattr(binance, "saved_key", lambda: ("k" * 20, "s" * 20))
    await desk.read_account(net)
    assert desk.has_key and desk.account is not None and desk.account_error == ""
    await desk.read_account(exchange({**RIGHTS, "enableWithdrawals": True}))
    assert desk.account is None and "enableWithdrawals" in desk.account_error
    await desk.read_account(httpx.AsyncClient(transport=httpx.MockTransport(lambda _: httpx.Response(200, json=[1]))))
    assert desk.account is None and desk.account_error
    monkeypatch.setattr(binance, "saved_key", lambda: None)
    await desk.read_account(net)
    assert not desk.has_key and desk.account_error == ""


def test_the_screens_compare_prices_and_name_the_news_ahead(client, monkeypatch):
    e = client.engine
    now = now_ms()
    end = now - now % HOUR
    for state in (e.states["BTC-PERP"], e.states["XAU-PERP"]):
        for name, rows in candles(end).items():
            state.merge_bars(name, rows, now)
    e.states["BTC-PERP"].quote = Quote(Decimal(100), Decimal(100), now)
    monkeypatch.setattr(e.desk, "prices", {"BTC-PERP": (101.0, 103.0), "XAU-PERP": (5.0, 7.0)})
    rows = {x["symbol"]: x for x in client.get("/api/connections").json()["binance"]["prices"]}
    assert rows["BTC-PERP"]["gap_pct"] == pytest.approx(2) and rows["BTC-PERP"]["same"]
    assert rows["XAU-PERP"]["ours"] is None is rows["XAU-PERP"]["gap_pct"] and not rows["XAU-PERP"]["same"]
    big = feeds.Event(now + HOUR, "Jobs Report", "USD", "High", "", "")
    monkeypatch.setattr(e.desk.news, "events", [big, feeds.Event(now + 30 * HOUR, "Too late", "USD", "High", "", "")])
    monkeypatch.setattr(
        e.desk.news, "headlines", {"crypto": [feeds.Headline(now, "Bitcoin falls", "x", "https://x", "crypto")]}
    )
    got = client.get("/api/prediction/BTC-PERP").json()
    assert [h["hours"] for h in got["found"]["horizons"]] == [1, 4, 24] and got["note"] == ""
    assert [x["name"] for x in got["big_news"]] == ["Jobs Report"] and got["headlines"]["down"] == 1
    monkeypatch.setattr("marketmind.api.desk_views.gold_market_open", lambda _: False)
    gold = client.get("/api/prediction/XAU-PERP").json()
    assert "closed" in gold["note"] and all(h["up"] is None for h in gold["found"]["horizons"])


def candles(end):
    """The newest 1,200 candles of each length, ending with the last full day, hour or so before `end`."""
    first = end - end % DAY - 833 * DAY
    rows = random_bars(40_048, 8, price=100, vol=0.2, step=1_800_000)
    rows = [replace(b, ts=first + i * 1_800_000) for i, b in enumerate(rows)]
    rows = [b for b in rows if b.ts < end]
    out = {}
    for name in {*FRAMES, "1h"}:
        n = TIMEFRAMES[name] // 1_800_000
        groups = [rows[i : i + n] for i in range(0, len(rows) - n + 1, n)][-1200:]
        out[name] = [
            replace(g[0], high=max(b.high for b in g), low=min(b.low for b in g), close=g[-1].close, closed=True)
            for g in groups
        ]
    return out


def test_high_win_rate_signals_do_not_change_later(frames):
    """Cutting the candles after a signal must not change it, or the tests would have looked into the future."""
    s = frames["1h"]
    costs = INSTRUMENTS["BTC-PERP"].costs
    whole = [x for x in high_win.judge(s, frames, costs, HOUR) if x[0] < 1500]
    end = int(s.ts[1500])
    early = {k: x.cut(int(np.searchsorted(x.ts + TIMEFRAMES[k], end, side="right"))) for k, x in frames.items()}
    again = high_win.judge(early["1h"], early, costs, HOUR)
    assert len(again) > 50 and [x[:3] for x in again] == [x[:3] for x in whole]
    assert np.allclose([x[3] for x in again], [x[3] for x in whole], atol=1e-9)
    assert {Side.LONG if x[1] > 0 else Side.SHORT for x in again} == {Side.LONG, Side.SHORT}
