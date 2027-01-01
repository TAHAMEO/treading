"""Exact numbers of the news, prediction, risk and own-trade parts, each worked out a second way or by hand."""

import json
import math
import statistics
from datetime import UTC, datetime
from itertools import pairwise
from pathlib import Path
from types import SimpleNamespace

import httpx
import numpy as np
import pytest

from marketmind.data import binance
from marketmind.engine import desk as desk_module
from marketmind.features.volatility import to_series
from marketmind.news import feeds, tone
from marketmind.research import journal, prediction
from marketmind.risk import report
from tests.helpers import random_bars
from tests.test_desk import RIGHTS, frames_from

MINUTE, HOUR, DAY = 60_000, 3_600_000, 86_400_000
NOW = 1_760_529_600_000


# --- prediction -----------------------------------------------------------------------------------------------
def test_the_prediction_gives_the_kept_numbers():
    """The kept answers come from the version that matched the research program to 8 decimals on real prices."""
    frames = frames_from(random_bars(9000, 5, step=1_800_000))
    kept = json.loads(Path(__file__).with_name("frozen_prediction.json").read_text())
    for market, want in kept.items():
        got = json.loads(json.dumps(prediction.predict(frames["1h"], frames, market)))
        assert (got["made_ts"], got["price"]) == (want["made_ts"], want["price"]) and len(got["horizons"]) == 3
        for a, b in zip(got["horizons"], want["horizons"], strict=True):
            assert (a["hours"], a["until"], a["tested"]) == (b["hours"], b["until"], b["tested"])
            for key in ("up", "low", "half_low", "half_high", "high"):
                assert a[key] == (None if b[key] is None else pytest.approx(b[key], rel=1e-9)), key
            for key in ("moments", "from", "inside_most", "inside_half", "right"):
                assert a["live"].get(key) == b["live"].get(key), key
            for x, y in zip(a["live"]["last"], b["live"]["last"], strict=True):
                assert list(x) == list(y)
                assert [v for v in x.values() if v is not None] == pytest.approx([v for v in y.values() if v is not None])


def test_the_usual_size_by_hand():
    close = np.exp(np.cumsum([0.0, 0.01, -0.02, 0.03]))
    moves = [0.0, 0.01, -0.02, 0.03]
    value, want = statistics.pvariance(moves), []
    for m in moves:
        value = 0.97 * value + 0.03 * m * m
        want.append(value)
    assert prediction.usual_size(close) == pytest.approx(want)


# --- risk ---------------------------------------------------------------------------------------------------------
def test_the_whole_risk_report_by_hand():
    p = [
        report.Position("A", "Gold", True, 2.0, 100.0, 95.0, 10.0),
        report.Position("B", "Coin", False, 1.0, 300.0, 310.0, 15.0),
    ]
    idea = {"win_rate": 0.7, "average_win": 0.5, "average_loss": -1.0, "mean_r": 0.05, "low": 0.0, "high": 0.1, "trades": 9}
    r = report.report(p, 1000.0, {}, [], {"x": idea})
    assert (r["stake"], r["stake_share"], r["worth"], r["leverage"]) == (25, 0.025, 500, 0.5)
    assert r["bad_day"] is None is r["bad_day_share"] and r["links"] == []
    assert r["gaps"] == [{"move_pct": k, "loss": 5 * k, "share": pytest.approx(k / 200)} for k in (1, 3, 5, 10)]
    assert r["positions"] == [
        {"market": "A", "name": "Gold", "side": "long", "worth": 200, "at_stop": 10, "share": 0.01},
        {"market": "B", "name": "Coin", "side": "short", "worth": 300, "at_stop": 15, "share": 0.015},
    ]
    n = r["ideas"]["x"]
    assert n["needed"] == pytest.approx(2 / 3) and (n["average_win"], n["average_loss"]) == (0.5, -1)
    assert [x["length"] for x in n["runs"]] == [3, 5, 7, 10] and (n["low"], n["high"], n["trades"]) == (0, 0.1, 9)
    chances = [x["chance"] for x in n["runs"]]
    assert chances == sorted(chances, reverse=True) and chances[0] > 0.8
    empty = report.report(p, 0.0, {}, [], {})
    assert empty["stake_share"] is empty["leverage"] is empty["gaps"][0]["share"] is empty["positions"][0]["share"] is None


def test_a_bad_day_of_two_markets_adds_them_hour_by_hour():
    a, b = (to_series(random_bars(700, k, step=HOUR)) for k in (1, 2))
    held = [report.Position("A", "", True, 2.0, 50.0, 0, 0), report.Position("B", "", False, 3.0, 20.0, 0, 0)]
    days = [100 * (a.close[i + 24] / a.close[i] - 1) - 60 * (b.close[i + 24] / b.close[i] - 1) for i in range(len(a) - 24)]
    got = report.report(held, 400.0, {"A": a, "B": b}, [], {})
    want = -float(np.quantile(days, 0.05))
    assert got["bad_day"] == pytest.approx(want) and got["bad_day_share"] == pytest.approx(want / 400)
    assert report.bad_day([held[0]], {"A": a.cut(124)}) is None and report.bad_day([held[0]], {"A": a.cut(130)}) is not None
    (link,) = report.moves_together({"A": a, "B": b})
    p, q = (np.diff(np.log(x.close)) for x in (a, b))
    assert link["hours"] == 699 and link["link"] == pytest.approx(statistics.correlation(p.tolist(), q.tolist()), abs=1e-9)


# --- own trades -----------------------------------------------------------------------------------------------
def some_trades(n=300, seed=4):
    rng, out, at = np.random.default_rng(seed), [], NOW - 400 * DAY
    for _ in range(n):
        start = at + int(rng.choice([2, 14, 15, 16, 200, 900])) * MINUTE
        at = start + int(rng.integers(1, 300)) * MINUTE
        net = float(np.round(rng.normal(1, 20), 2))
        stop = None if rng.random() < 0.3 else 1.0
        out.append(journal.OwnTrade(start, at, str(rng.choice(["A", "B"])), "long", 1, 1, 1, stop, net))
    return out


def test_every_number_of_the_review_against_plain_python():
    rows = some_trades()
    r, nets = journal.review(rows[::-1]), [t.net for t in rows]
    wins, losses = [x for x in nets if x > 0], [x for x in nets if x <= 0]
    near = lambda x: pytest.approx(x, abs=1e-9)  # noqa: E731
    assert (r["trades"], r["wins"], r["win_rate"]) == (300, len(wins), near(len(wins) / 300))
    assert (r["total"], r["average"]) == (near(sum(nets)), near(statistics.fmean(nets)))
    assert (r["average_win"], r["average_loss"]) == (near(statistics.fmean(wins)), near(statistics.fmean(losses)))
    assert r["profit_factor"] == near(sum(wins) / -sum(losses)) and (r["best"], r["worst"]) == (max(nets), min(nets))
    assert r["needed_win_rate"] * r["average_win"] + (1 - r["needed_win_rate"]) * r["average_loss"] == near(0)
    marks = "".join("W" if x > 0 else "L" for x in nets)
    assert r["losing_run"] == max(map(len, marks.split("W")))
    path = [0.0, *np.cumsum(nets).tolist()]
    assert r["biggest_fall"] == near(max(max(path[: i + 1]) - path[i] for i in range(len(path))))
    assert r["curve"][-1] == [rows[-1].closed, near(round(path[-1], 2))] and len(r["curve"]) == 300
    held = lambda won: statistics.median((t.closed - t.opened) / MINUTE for t in rows if (t.net > 0) == won)  # noqa: E731
    assert (r["win_minutes"], r["loss_minutes"]) == (held(True), held(False))
    rushed = [b.net for a, b in pairwise(rows) if a.net <= 0 and b.opened - a.closed <= 15 * MINUTE]
    assert (r["soon_after_loss"]["trades"], r["soon_after_loss"]["total"]) == (len(rushed), near(sum(rushed)))
    assert r["without_stop"] == sum(t.stop is None for t in rows) and (r["from"], r["to"]) == (
        rows[0].closed,
        rows[-1].closed,
    )
    for name, key in (
        ("symbols", lambda t: t.symbol),
        ("days", lambda t: datetime.fromtimestamp(t.opened / 1000, UTC).strftime("%A")),
        ("hours", lambda t: "{:02} to {:02}".format(*(lambda h: (h, h + 6))(t.opened % DAY // HOUR // 6 * 6))),
    ):
        want = {k: near(sum(t.net for t in rows if key(t) == k)) for k in {key(t) for t in rows}}
        assert {g["name"]: g["total"] for g in r[name]} == want, name


def test_a_long_curve_is_thinned_and_still_ends_right():
    rows = some_trades(1000)
    curve = journal.review(rows)["curve"]
    assert 400 <= len(curve) <= 510 and curve[-1][1] == round(sum(t.net for t in rows), 2)


def test_the_likely_win_rate_against_the_textbook():
    """Wilson's range solved directly: the shares whose distance from what was seen is exactly 1.96 errors."""
    for wins, count in ((8, 10), (140, 200), (0, 5)):
        for share in journal.likely_share(wins, count):
            p = max(share, 0.0)  # a rounding error of the last digit
            assert abs(wins / count - p) == pytest.approx(1.96 * math.sqrt(p * (1 - p) / count), abs=1e-9)
    assert journal.likely_share(8, 10) == pytest.approx((0.4902, 0.9433), abs=1e-4) and journal.likely_share(0, 0) == (0, 1)


def trades(nets, stop=1.0, minutes=(60, 60), gap=100):
    at, out = NOW, []
    for n in nets:
        end = at + minutes[n <= 0] * MINUTE
        out.append(journal.OwnTrade(at, end, "X", "long", 1, 1, 1, stop, n))
        at = end + gap * MINUTE
    return out


def says(rows, words):
    return any(words in x["text"] for x in journal.review(rows)["lessons"])


def test_each_lesson_appears_only_when_it_is_true():
    fine = [3.0, 2.0, -1.0] * 12
    assert journal.review(trades(fine))["lessons"] == [
        {
            "kind": "good",
            "text": "You win 67% of your trades. With wins and losses of your size you need 29% just to break even.",
        }
    ]
    assert says(trades(fine, minutes=(60, 91)), "losing trades 1.5 times") and not says(
        trades(fine, minutes=(60, 90)), "times as long"
    )
    few = [*trades(fine[:7], None), *trades(fine)[7:]]
    many = [*trades(fine[:8], None), *trades(fine)[8:]]
    assert not says(few, "had no stop") and says(many, "8 of 36 trades had no stop")
    assert not says(trades(fine, None), "no stop"), "a file without stops says nothing about stops"
    assert says(trades([*fine, 100.0]), "More than half of your profit") and not says(trades(fine), "More than half")
    assert says(trades([1.0, 1.0, -1.0, -3.0] * 12, gap=5), "within 15 minutes") and not says(
        trades([1.0, 1.0, -1.0, -3.0] * 12, gap=16), "within 15 minutes"
    )


def test_costs_that_are_already_inside_are_not_taken_twice():
    head = "symbol,side,opened,closed,{},commission\nX,buy,2025-10-01 10:00,2025-10-01 11:00,10,2\n"
    assert journal.parse(head.format("profit").encode())[0][0].net == 8
    assert journal.parse(head.format("net_profit").encode())[0][0].net == 10


# --- Binance --------------------------------------------------------------------------------------------------
async def test_every_field_of_a_binance_account(monkeypatch):
    monkeypatch.setattr(binance, "now_ms", lambda: NOW)
    asked = {}

    def answer(r):
        asked[r.url.path] = dict(r.url.params)
        row = {"symbol": "BTCUSDT", "entryPrice": "100", "markPrice": "90", "liquidationPrice": "40"}
        return httpx.Response(200, json={
            "/sapi/v1/account/apiRestrictions": RIGHTS,
            "/api/v3/account": {"balances": [{"asset": a, "free": f, "locked": k} for a, f, k in
                                             (("BTC", "0.5", "0.1"), ("ETH", "0", "2"), ("OLD", "0", "0"))]},
            "/fapi/v3/positionRisk": [{**row, "positionAmt": "0.2", "unRealizedProfit": "-2"}, {"symbol": "X",
                                       "positionAmt": "-3", "entryPrice": "7"}],
            "/fapi/v1/income": [{"time": 5, "symbol": "BTCUSDT", "incomeType": k, "income": "-1.5", "asset": "USDT"}
                                for k in ("REALIZED_PNL", "COMMISSION", "FUNDING_FEE", "TRANSFER", "WELCOME_BONUS")],
        }[r.url.path])  # fmt: skip

    got = await binance.Reader(httpx.AsyncClient(transport=httpx.MockTransport(answer)), "k" * 20, "s" * 20).read()
    assert got.checked_ts == NOW and got.notes == []
    assert got.balances == [{"asset": "BTC", "free": 0.5, "locked": 0.1}, {"asset": "ETH", "free": 0.0, "locked": 2.0}]
    assert got.positions == [
        {"symbol": "BTCUSDT", "side": "long", "size": 0.2, "entry": 100, "price": 90, "result": -2, "closed_by_force_at": 40},
        {"symbol": "X", "side": "short", "size": 3, "entry": 7, "price": 0, "result": 0, "closed_by_force_at": 0},
    ]
    assert [r["kind"] for r in got.results] == ["REALIZED_PNL", "COMMISSION", "FUNDING_FEE"]
    assert got.results[0] == {"ts": 5, "symbol": "BTCUSDT", "kind": "REALIZED_PNL", "amount": -1.5, "asset": "USDT"}
    assert int(asked["/fapi/v1/income"]["startTime"]) == NOW - 90 * DAY and asked["/fapi/v1/income"]["limit"] == "1000"
    assert all(x["recvWindow"] == "5000" and x["timestamp"] == str(NOW) for x in asked.values())


@pytest.mark.parametrize(
    "code,words", [(-1021, "clock"), (-1022, "secret does not belong"), (-2014, "not a Binance key"), (-2015, "not accept"),
                   (-9, r"refused the request \(code -9\)")],
)  # fmt: skip
async def test_every_refusal_of_binance_has_its_words(code, words):
    client = httpx.AsyncClient(transport=httpx.MockTransport(lambda _: httpx.Response(400, json={"code": code})))
    with pytest.raises(binance.BinanceError, match=words):
        await binance.Reader(client, "k" * 20, "s" * 20).read()


# --- news -----------------------------------------------------------------------------------------------------
DRIVERS = [
    ("the dollar falls", "a weaker dollar", 1, 1), ("a stronger dollar", "a stronger dollar", -1, -1),
    ("yields drop", "falling bond yields", 1, 1), ("rising treasury yields", "rising bond yields", -1, -1),
    ("rate cut", "talk of lower interest rates", 1, 1), ("hawkish Fed", "talk of higher interest rates", -1, -1),
    ("missile strike", "war or tension", 1, -1), ("ceasefire", "hopes of peace", -1, 1),
    ("new tariffs", "worry about trade or debt", 1, -1), ("trade deal", "calmer markets", -1, 1),
    ("haven demand", "a search for safety", 1, -1), ("central banks buy", "central banks buying gold", 1, 0),
    ("ETF inflows", "money flowing into funds", 1, 1), ("ETF outflows", "money leaving funds", -1, -1),
    ("exchange hacked", "trouble in crypto", 0, -1), ("ETF approval", "more use of crypto", 0, 1),
    ("another headwind", "a headwind", -1, -1), ("a tailwind", "a tailwind", 1, 1),
    ("recession", "worry about the economy", 1, -1),
]  # fmt: skip


@pytest.mark.parametrize("words,reason,gold,coin", DRIVERS)
def test_every_reason_has_its_side_for_each_market(words, reason, gold, coin):
    r = tone.read(f"Markets today: {words}")
    assert r.reasons == {"gold": ((reason, gold),) if gold else (), "crypto": ((reason, coin),) if coin else ()}
    assert (r.tone("gold"), r.tone("crypto")) == (gold, coin)


def test_every_reason_is_in_the_list_above():
    assert [(why, g, c) for _, why, g, c in tone.DRIVERS] == [x[1:] for x in DRIVERS]


def test_when_the_calendar_still_counts_as_read():
    def covers(first, age=0):
        return feeds.News(events=[feeds.Event(NOW + first, "x", "USD", "High", "", "")], events_ts=NOW - age).covers(NOW)

    assert covers(0) and covers(-8 * DAY + 1) and not covers(-8 * DAY) and covers(2 * DAY - 1) and not covers(2 * DAY)
    assert covers(0, feeds.FRESH_MS) and not covers(0, feeds.FRESH_MS + 1) and not covers(0, -1)
    assert not feeds.News(events_ts=NOW).covers(NOW)


def test_the_summary_by_hand():
    def row(way, age=0, guess=False, why=()):
        return {"ts": NOW - age, "tone": way, "guess": guess, "reasons": [{"text": t, "side": s} for t, s in why]}

    rows = [row(1, why=[("a", 1)]), row(1, DAY, why=[("a", 1), ("b", -1)]), row(1), row(-1), row(0), row(0)]
    got = feeds.summary([*rows, row(-1, DAY + 1), row(-1, guess=True)], NOW)
    assert (got["headlines"], got["up"], got["down"], got["silent"], got["share_up"]) == (6, 3, 1, 2, 0.75)
    assert got["word"] == "UNKNOWN" and got["reasons"][0] == {"text": "a", "side": 1, "count": 2}
    for up, down, word in (
        (13, 7, "UP"),
        (12, 8, "MIXED"),
        (7, 13, "DOWN"),
        (8, 12, "MIXED"),
        (5, 0, "UP"),
        (4, 0, "UNKNOWN"),
    ):
        assert feeds.summary([row(1)] * up + [row(-1)] * down, NOW)["word"] == word, (up, down)
    assert feeds.summary([], NOW)["share_up"] is None


def test_the_mood_index_is_read_exactly():
    body = {"data": [{"timestamp": "200", "value": "80", "value_classification": "Greed"},
                     {"timestamp": "100", "value": "0", "value_classification": "Fear"}]}  # fmt: skip
    assert feeds.parse_mood(json.dumps(body).encode()) == [(100_000, 0, "Fear"), (200_000, 80, "Greed")]
    body["data"][0]["value"] = "101"
    with pytest.raises(ValueError, match="range"):
        feeds.parse_mood(json.dumps(body).encode())


# --- how often other websites are asked ---------------------------------------------------------------------
class Time:
    """A clock that only moves when the app waits."""

    def __init__(self, end):
        self.now, self.end, self.sleeps = 1000.0, 1000.0 + end, []

    def stand_in(self, monkeypatch):
        real = desk_module.asyncio

        async def sleep(seconds):
            self.sleeps.append(seconds)
            self.now += seconds
            if self.now >= self.end:
                raise InterruptedError

        async def wait_for(waiting, seconds):
            waiting.close()
            await sleep(seconds)
            raise TimeoutError

        monkeypatch.setattr(
            desk_module,
            "asyncio",
            SimpleNamespace(
                sleep=sleep, wait_for=wait_for, Event=real.Event, to_thread=real.to_thread,
                get_running_loop=lambda: SimpleNamespace(time=lambda: self.now),
            ),
        )  # fmt: skip


async def test_websites_are_asked_as_seldom_as_promised(monkeypatch):
    time, asked = Time(3 * 3600), {"calendar": [], "headlines": [], "mood": []}
    time.stand_in(monkeypatch)
    for name in asked:

        async def read(*_, name=name):
            asked[name].append(time.now - 1000)
            if name == "mood" and len(asked[name]) == 1:
                raise ValueError

        monkeypatch.setattr(feeds, f"read_{name}", read)
    desk = desk_module.Desk()
    with pytest.raises(InterruptedError):
        await desk.read_news(None, lambda: True)
    assert asked["calendar"] == [0, 3600, 7200] and asked["headlines"] == [600 * k for k in range(18)]
    assert asked["mood"] == [0, 300, 3900, 7500], "after a failure it tries again in 5 minutes"
    assert desk.news.errors == {} and set(time.sleeps) == {5}


async def test_the_account_is_read_every_ten_minutes_or_when_a_key_changes(monkeypatch):
    time, read, desk = Time(1500), [], desk_module.Desk()
    time.stand_in(monkeypatch)

    async def prices(_):
        if time.now == 1030:
            desk.look_again()
        return {"BTC-PERP": (1.0, 2.0)}

    async def account(_):
        read.append(time.now - 1000)

    monkeypatch.setattr(binance, "prices", prices)
    monkeypatch.setattr(desk, "read_account", account)
    with pytest.raises(InterruptedError):
        await desk.read_binance(None)
    assert read == [0, 30, 630, 1230] and set(time.sleeps) == {15}


async def test_when_no_paper_can_be_read_it_is_not_called_read():
    async with httpx.AsyncClient(transport=httpx.MockTransport(lambda _: httpx.Response(503))) as client:
        news = feeds.News()
        with pytest.raises(httpx.HTTPStatusError):
            await feeds.read_headlines(client, news, NOW)
        assert news.headlines_ts == 0
        with pytest.raises(ValueError, match="too long"):
            big = httpx.MockTransport(lambda _: httpx.Response(200, content=bytes(5_000_001)))
            await feeds.read_mood(httpx.AsyncClient(transport=big), news)


def test_the_chance_of_a_losing_run_counts_a_hundred_trades():
    idea = {"win_rate": 0.7, "average_win": 0.5, "average_loss": -1.0, "mean_r": 0.05, "low": 0.0, "high": 0.1, "trades": 9}
    # Worked out trade by trade: the chance to have had k losses in a row at least once.
    for run in report.needs(idea)["runs"]:
        states = [1.0] + [0.0] * run["length"]
        for _ in range(100):
            new = [0.7 * sum(states[:-1])] + [0.3 * x for x in states[:-1]]
            new[-1] += states[-1]
            states = new
        assert run["chance"] == pytest.approx(states[-1])
    assert report.RISKS == (0.25, 0.5, 1.0, 2.0, 3.0) and desk_module.Desk().has_key is False
