"""Answers questions from the app's own records. Each answer is made of facts with their source, in ready sentences.

No language model is needed. One on this computer may word the same facts, and its answer is thrown away when it holds a
number that is not in them. It gets no tools, so it can change nothing.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from decimal import Decimal
from typing import TYPE_CHECKING, Any

from marketmind.core.clock import now_ms
from marketmind.engine import challenge, forecasts, plan, registry
from marketmind.engine.today import today
from marketmind.ledger.ledger import LedgerName
from marketmind.research import three_way
from marketmind.strategy.signals import STRATEGIES

if TYPE_CHECKING:
    from marketmind.engine.app import Engine

EXAMPLES = {
    "en": ("Why wait right now?", "What is the record of the forecasts?", "What was my most expensive mistake?",
           "What if the spread doubles?", "Can 20 dollars become 100 in a day?"),
    "ur": ("Abhi WAIT kyun hai?", "Is forecast ka record kya hai?", "Meri sab se mehngi ghalti kya thi?",
           "Agar spread double ho jaye to result kya hoga?", "Kya 20 dollar ek din mein 100 ban sakte hain?"),
}  # fmt: skip
WORDS: dict[str, tuple[str, ...]] = {
    "challenge": ("20 dollar", "20 se 100", "20 to 100", "100 ban", "challenge", "hundred", "chal lenge", "ek din mein"),
    "costs": ("spread", "cost", "fee", "kharch", "double", "dugn", "mehnga ho"),
    "mistake": ("mistake", "ghalti", "galti", "mehngi", "expensive", "worst trade", "nuqsan", "habit"),
    "forecast": ("forecast", "record", "prediction", "peshgoi", "andaza", "accura", "sahi"),
    "risk": ("risk", "khatra", "limit", "budget", "drawdown"),
    "results": ("win rate", "result", "nateeja", "kamaya", "profit", "jeet", "haar", "account", "paper"),
    "news": ("news", "khabar", "headline", "calendar", "cpi", "fed"),
    "wait": ("wait", "why", "kyun", "trade kar", "buy", "sell", "khareed", "bech", "abhi", "now", "setup"),
}
"""Asked from top to bottom: the first topic whose words are in the question is the answer."""


@dataclass(frozen=True, slots=True)
class Card:
    """Where a fact comes from, and the screen that shows the whole record."""

    title: str
    source: str
    ts: int
    screen: str
    facts: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class Answer:
    topic: str
    lines: tuple[str, ...]
    cards: tuple[Card, ...]


def topic_of(question: str) -> str:
    q = question.lower()
    return next((t for t, words in WORDS.items() if any(w in q for w in words)), "help")


def answer(e: Engine, question: str, language: str, live: dict[int, dict[str, Any]] | None = None) -> Answer:
    topic, ur, now = topic_of(question), language == "ur", now_ms()
    maker = {"wait": _wait, "forecast": _forecast, "mistake": _mistake, "costs": _costs, "challenge": _challenge,
             "risk": _risk, "results": _results, "news": _news}.get(topic)  # fmt: skip
    if maker is None:
        line = (
            "Main sirf app ke apne record se jawab deta hoon. Neeche diye gaye sawalon mein se koi poochein."
            if ur else "I only answer from the app's own records. Try one of the questions below."
        )  # fmt: skip
        return Answer("help", (line,), ())
    lines, cards = _forecast(e, ur, now, live) if maker is _forecast else maker(e, ur, now)
    return Answer(topic, tuple(lines), tuple(cards))


Made = tuple[list[str], list[Card]]


def _wait(e: Engine, ur: bool, now: int) -> Made:
    t = today(e, now)
    best = t["best"]
    if best:
        levels = f"{best['entry']:.{best['decimals']}f}, stop {best['stop']:.{best['decimals']}f}"
        facts = (f"{best['strategy_name']} on {best['market']} ({best['timeframe']})", f"Entry {levels}", "All checks passed")
        line = (
            f"Abhi ek setup ijazat ke saath maujood hai: {best['strategy_name']}, {best['market']}. Entry {levels}. "
            "Yeh sirf kaghazi trade ki ijazat hai, munafe ka waada nahi."
            if ur else f"One setup is allowed right now: {best['strategy_name']} on {best['market']}. Entry {levels}. "
            "Allowed means as a paper trade. It is not a promise."
        )  # fmt: skip
        return [line], [Card("Setup", "Signals and the safety gate", now, "setups", facts)]
    head = "Abhi WAIT is liye hai:" if ur else "The answer is WAIT, because:"
    steps = "Yeh badlega to dobara dekhein:" if ur else "What has to change first:"
    lines = [head, *t["reasons"], steps, *t["next"]]
    near = [
        f"{m['name']} {w['timeframe']}: {'above' if w['side'] == 'LONG' else 'below'} {w['price']:.{m['decimals']}f}"
        + (f" ({w['away_pct']:+.2f}%)" if w["away_pct"] is not None else "")
        for m in t["markets"] for w in m["waits"]
    ]  # fmt: skip
    return lines, [
        Card("Why", "The safety gate, checked just now", now, "home", tuple(t["reasons"])),
        Card("Nearest levels", "Closed candles of each market", now, "chart", tuple(near)),
    ]


def live_marks(db: sqlite3.Connection) -> dict[int, dict[str, Any]]:
    """How the forecasts of the model in use came out, all markets together."""
    model = registry.one(db, registry.CHAMPION) or three_way.TABLE
    out = {}
    for hours in three_way.HOURS:
        mine = forecasts.read(db, "model = ? AND hours = ?", (model, hours))
        waiting = sum(r["state"] == forecasts.WAITING for r in mine)
        out[hours] = {**forecasts.marks(mine, (1 / 3, 1 / 3, 1 / 3)), "waiting": waiting}
    return out


def _forecast(e: Engine, ur: bool, now: int, live: dict[int, dict[str, Any]] | None = None) -> Made:
    model = registry.one(e.db, registry.CHAMPION) or three_way.TABLE
    facts, lines = [], []
    for hours, m in (live or live_marks(e.db)).items():
        waiting = m["waiting"]
        if not m["done"]:
            facts.append(f"{hours} h: none finished yet, {waiting} still waiting")
            continue
        facts.append(
            f"{hours} h: {m['done']} finished ({m['separate']} that do not overlap), range held {100 * m['inside']:.0f}%, "
            f"direction right {100 * m['right']:.0f}%, {waiting} waiting"
        )
    tested = three_way.model()["horizons"]["4"]["tested"]["gold"]
    past = f"4 h gold, years it never saw: direction right {100 * tested['right']:.0f}% of three possible answers"
    lines.append(
        "Yeh record is computer par hone se pehle likhe gaye forecast ka hai. Jo waqt pura nahi hua, woh ginti mein nahi."
        if ur else "This is the record of forecasts written down on this computer before their time was over. "
        "Forecasts that are not over yet are not scored."
    )  # fmt: skip
    lines += facts
    lines.append(
        "80% wali range ka kaam kareeb 80% dafa theek hona hai. Simt (upar ya neeche) ka andaza kamzor hai."
        if ur else "The 80% range should hold about 80% of the time. The direction is weak, so never trade on it alone."
    )  # fmt: skip
    return lines, [
        Card("Live record", f"Forecast record, model {model}", now, "prediction", tuple(facts)),
        Card("Tested before", "Long test on later years", now, "prediction", (past,)),
    ]


def _mistake(e: Engine, ur: bool, now: int) -> Made:
    own = e.own_trades()
    if own:
        worst = min(own, key=lambda t: t.net)
        if worst.net < 0:
            fact = f"{worst.symbol} {worst.side}: {worst.net:+.2f}"
            line = (
                f"Aap ki imported trades mein sab se bari haar: {fact}. My trades screen par aadatein bhi dekhein."
                if ur else f"The biggest loss in your imported trades: {fact}. My trades also shows which habits cost money."
            )  # fmt: skip
            return [line], [Card("Your own trades", "Files you imported", worst.closed, "journal", (fact,))]
    row = e.db.execute(
        "SELECT * FROM trades WHERE status='CLOSED' AND ledger='PAPER' "
        "ORDER BY CAST(gross AS REAL) - CAST(costs AS REAL) LIMIT 1"
    ).fetchone()
    net = None if row is None else Decimal(row["gross"]) - Decimal(row["costs"])
    if row is None or net is None or net >= 0:
        line = (
            "Abhi tak koi haari hui trade record mein nahi, is liye mehngi ghalti nahi bata sakta."
            if ur else "There is no losing trade on record yet, so there is no most expensive mistake."
        )  # fmt: skip
        return [line], []
    name = e.states[row["symbol"]].inst.name
    idea = STRATEGIES[row["strategy"]].name if row["strategy"] in STRATEGIES else "Your own idea"
    over = -net - Decimal(row["risk"])
    facts = (f"Trade {row['id']}: {idea}, {name}", f"Result {net:+.2f} USD, planned risk {Decimal(row['risk']):.2f} USD",
             f"Ended by {row['exit_reason']}")  # fmt: skip
    planned = over <= Decimal(row["risk"]) / 10
    if ur:
        told = "Nuqsan plan ke andar tha, yaani yeh ghalti nahi, kaam ka kharcha hai." if planned else (
            f"Nuqsan plan se {over:.2f} USD zyada tha. Price stop se aage nikal gayi.")  # fmt: skip
        line = f"Sab se mehngi kaghazi trade: {facts[0]}. {facts[1]}. {told}"
    else:
        told = "The loss stayed inside the plan, so it is a cost of trading and not a mistake." if planned else (
            f"The loss was {over:.2f} USD more than planned. Price jumped past the stop.")  # fmt: skip
        line = f"The most expensive paper trade: {facts[0]}. {facts[1]}. {told}"
    return [line], [Card("Paper trade", "Paper account (simulated)", row["closed_ts"], "paper", facts)]


def _costs(e: Engine, ur: bool, now: int) -> Made:
    cases = plan.cost_cases()
    lines, facts = [], []
    for idea in ("smart_breakout", "high_win_rate", "trend_follow"):
        one, two = cases[idea]["1"], cases[idea]["2"]
        facts.append(
            f"{STRATEGIES[idea].name}: {one['mean_r']:+.3f} R with normal costs, {two['mean_r']:+.3f} R with double costs "
            f"(win rate {100 * one['win_rate']:.1f}% and {100 * two['win_rate']:.1f}%)"
        )
    lines.append(
        "Agar spread aur baqi kharche dugne ho jayein to purane data par ausat nateeja yeh hai:"
        if ur else "With double spread and other costs, the average result on past years was:"
    )  # fmt: skip
    lines += facts
    lines.append(
        "Dugne kharche par koi bhi idea sabit nahi rehta. Is liye kam kharche wala broker bohot zaroori hai."
        if ur else "With double costs no idea stays proven. Low costs matter more than any indicator."
    )  # fmt: skip
    return lines, [
        Card("Cost test", "Long test on later years, all trades again with higher costs", now, "research", tuple(facts))
    ]


def _challenge(e: Engine, ur: bool, _: int) -> Made:
    m = challenge.measured()
    days = m["plans"][0]["days"]
    normal = next(p for p in m["plans"] if p["risk"] == 2)
    bold = max(m["bold"], key=lambda p: p["reached"] / p["days"])
    reached, empty = 100 * bold["reached"] / bold["days"], 100 * bold["empty"] / bold["days"]
    facts = (
        f"2% risk: 0 of {days} days reached 100. Best day {normal['best']:.2f} USD",
        f"All money on one trade a day, best plan: {reached:.0f}% of days reached 100, {empty:.0f}% lost everything",
    )
    now_on = challenge.current(e.db)
    lines = [
        (f"Seedha jawab: samajhdaar risk par nahi. {days} dinon mein ek din bhi 20 se 100 nahi bane. "
         f"Sab kuch daao par lagane se {reached:.0f}% din 100 bane, lekin {empty:.0f}% din saare 20 chale gaye.")
        if ur else
        (f"Honestly: not at a sensible risk. In {days} days, 20 never became 100 in one day. "
         f"Betting everything reached 100 on {reached:.0f}% of days, and lost all 20 on {empty:.0f}%.")
    ]  # fmt: skip
    if now_on:
        balance = e.ledger.balance(LedgerName.CHALLENGE)
        lines.append(f"{'Kaghazi challenge ab' if ur else 'The paper challenge stands at'} {balance:.2f} USD.")
    return lines, [Card("Measured", "Every day of five years, costs included", m["last_day"], "challenge", facts)]


def _risk(e: Engine, ur: bool, now: int) -> Made:
    a, s = e.account(LedgerName.PAPER, now), e.settings
    left = a["day_start"] * s.max_daily_loss_pct / 100 - max(a["day_start"] - a["equity"], Decimal(0))
    facts = (
        f"Account {a['equity']:.2f} USD",
        f"Risk per trade {s.risk_per_trade_pct}%",
        f"Left of today's loss limit {max(left, Decimal(0)):.2f} USD",
        f"At risk in open trades {a['open_risk']:.2f} USD",
    )
    lines = ["Kaghazi account ka khatra abhi:" if ur else "The risk of the paper account right now:", *facts]
    return lines, [Card("Limits", "Paper account and your settings", now, "risk", facts)]


def _results(e: Engine, ur: bool, now: int) -> Made:
    rows = e.db.execute("SELECT gross, costs, risk FROM trades WHERE ledger='PAPER' AND status='CLOSED'").fetchall()
    if not rows:
        return ["Abhi koi kaghazi trade band nahi hui." if ur else "No paper trade has closed yet."], []
    nets = [Decimal(r["gross"]) - Decimal(r["costs"]) for r in rows]
    won = sum(n > 0 for n in nets)
    facts = (
        f"{len(nets)} closed, {won} won ({100 * won / len(nets):.0f}%)",
        f"Result {sum(nets, Decimal(0)):+.2f} USD after costs",
    )
    few = "30 se kam trades par yeh sharah bharose ke qabil nahi." if ur else "Below 30 trades this share means little."
    return [*facts, *([few] if len(nets) < 30 else [])], [
        Card("Paper trades", "Paper account (simulated)", now, "paper", facts)
    ]


def _news(e: Engine, ur: bool, now: int) -> Made:
    ahead = [(ts, name) for ts, name in e.desk.news.big() if ts > now][:3]
    if not ahead:
        return ["Is haftay koi bari khabar baqi nahi, ya calendar abhi nahi mila." if ur
                else "No big release is left this week, or the calendar has not arrived."], []  # fmt: skip
    facts = tuple(f"{name}, in {max((ts - now) // 3_600_000, 0)} hours" for ts, name in ahead)
    head = (
        f"Bari khabron ke aas paas {e.settings.news_block_minutes} minute naye trades band rehte hain:"
        if ur else f"New trades stop {e.settings.news_block_minutes} minutes around big news:"
    )  # fmt: skip
    return [head, *facts], [Card("Calendar", "Economic calendar of this week", e.desk.news.events_ts, "news", facts)]
