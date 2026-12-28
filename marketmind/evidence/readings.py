"""The 21 evidence categories. Each says what it shows, or exactly why it cannot say anything.

Groups get one vote each, so five similar indicators cannot pose as five independent reasons.
Missing evidence is missing: it never counts as neutral. None of this feeds the safety gate.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

import numpy as np

from marketmind.core.types import TIMEFRAMES, Availability, Direction, Reading
from marketmind.data.cftc import CotWeek, net_rank
from marketmind.engine.analysis import HIGHER, Analysis
from marketmind.engine.market import MarketState

A, D = Availability, Direction
GROUPS = ("Trend", "Volatility", "Structure", "Order flow", "Futures data", "Large traders")
CATEGORIES: tuple[tuple[str, str, str], ...] = (
    ("trend", "Trend", "Trend"),
    ("higher_trend", "Trend", "Bigger trend"),
    ("momentum", "Trend", "Momentum"),
    ("volatility", "Volatility", "How busy the market is"),
    ("bands", "Volatility", "Bollinger position"),
    ("squeeze", "Volatility", "Quiet spell and release"),
    ("break", "Structure", "Break of structure"),
    ("change", "Structure", "Change of character"),
    ("sweep", "Structure", "Sweep of a high or low"),
    ("order_block", "Structure", "Order-block candidate"),
    ("gap", "Structure", "Price gap (FVG)"),
    ("value", "Structure", "Value area"),
    ("delta", "Order flow", "Buying against selling"),
    ("running_delta", "Order flow", "Running delta"),
    ("imbalance", "Order flow", "Order-book balance"),
    ("walls", "Order flow", "Large displayed orders"),
    ("large_trades", "Order flow", "Large trades"),
    ("open_interest", "Futures data", "Open interest"),
    ("funding", "Futures data", "Funding rate"),
    ("liquidations", "Futures data", "Forced closes"),
    ("large_traders", "Large traders", "Weekly fund positions"),
)
RECENT_BARS = 12


@dataclass(frozen=True, slots=True)
class View:
    state: MarketState
    timeframe: str
    now: int
    main: Analysis | None
    higher: Analysis | None
    cot: list[CotWeek]
    cot_error: str
    walls: list[dict[str, float | str | int]]


Found = tuple[str, Direction, float | None]


class Missing(Exception):
    def __init__(self, availability: Availability, text: str) -> None:
        super().__init__(text)
        self.availability = availability
        self.text = text


def _main(v: View) -> Analysis:
    status, text = v.state.bars_status(v.timeframe, v.now)
    if status is not A.VERIFIED:
        raise Missing(status, text)
    if v.main is None:
        raise Missing(A.COLLECTING, "Not enough candles yet.")
    return v.main


def _channel(v: View, name: str) -> None:
    status, text = v.state.status(name, v.now)
    if status is not A.VERIFIED:
        raise Missing(status, text)


def _known(x: float) -> float:
    if np.isnan(x):
        raise Missing(A.COLLECTING, "Not enough candles yet.")
    return float(x)


def _lean(x: float, limit: float) -> Direction:
    return D.UP if x > limit else D.DOWN if x < -limit else D.NONE


def _word(d: Direction, up: str, down: str, flat: str) -> str:
    return up if d is D.UP else down if d is D.DOWN else flat


def _trend_of(a: Analysis) -> Direction:
    fast, slow, size = (_known(x[-1]) for x in (a.context.v.ema_fast, a.context.v.ema_slow, a.context.v.atr))
    return _lean(fast - slow, 0.25 * size)


def trend(v: View) -> Found:
    d = _trend_of(_main(v))
    return _word(d, "Prices are trending up.", "Prices are trending down.", "There is no clear trend."), d, None


def higher_trend(v: View) -> Found:
    name = HIGHER.get(v.timeframe)
    if name is None:
        raise Missing(A.NOT_SUPPORTED, "There is no bigger timeframe to compare with.")
    status, text = v.state.bars_status(name, v.now)
    if status is not A.VERIFIED:
        raise Missing(status, text)
    if v.higher is None:
        raise Missing(A.COLLECTING, "Not enough bigger candles yet.")
    d = _trend_of(v.higher)
    return _word(d, f"The {name} trend is up.", f"The {name} trend is down.", f"The {name} trend is flat."), d, None


def momentum(v: View) -> Found:
    a = _main(v)
    move = float(a.context.s.close[-1] - a.context.s.close[-11]) / _known(a.context.v.atr[-1])
    d = _lean(move, 1.0)
    text = _word(d, "Price rose quickly", "Price fell quickly", "Price barely moved")
    return f"{text}: {move:+.1f} average candles over the last 10.", d, move


def volatility(v: View) -> Found:
    r = _known(_main(v).context.v.atr_rank[-1])
    text = "Unusually busy" if r >= 0.8 else "Unusually quiet" if r <= 0.2 else "Normal activity"
    return f"{text}: busier than {r:.0%} of recent candles.", D.NONE, r


def bands(v: View) -> Found:
    b = _known(_main(v).context.v.percent_b[-1])
    place = "above the upper band" if b > 1 else "below the lower band" if b < 0 else f"{b:.0%} of the way up the bands"
    return f"Price is {place}.", D.NONE, b


STATE_TEXT = {
    "SQUEEZE": "The market is unusually quiet. A bigger move often follows, but not its direction.",
    "RELEASE_UP": "A quiet spell just ended with a move up.",
    "RELEASE_DOWN": "A quiet spell just ended with a move down.",
    "WALKING_UP": "Price keeps closing near the upper band.",
    "WALKING_DOWN": "Price keeps closing near the lower band.",
    "WIDE": "The bands are wide after a big move.",
    "NORMAL": "The bands look normal.",
}


def squeeze(v: View) -> Found:
    state = _main(v).state
    if state == "UNKNOWN":
        raise Missing(A.COLLECTING, "Not enough candles yet.")
    d = D.UP if state in ("RELEASE_UP", "WALKING_UP") else D.DOWN if state in ("RELEASE_DOWN", "WALKING_DOWN") else D.NONE
    return STATE_TEXT[state], d, None


def _event(v: View, kinds: tuple[str, ...], up: str, down: str, none: str) -> Found:
    a = _main(v)
    oldest = a.last_ts - RECENT_BARS * TIMEFRAMES[v.timeframe]
    recent = [e for e in a.context.events if e.kind in kinds and e.confirm_ts > oldest and e.ended_ts is None]
    if not recent:
        return none, D.NONE, None
    e = recent[-1]
    d = D(e.direction)
    return f"{_word(d, up, down, none)} at {e.price:.{v.state.inst.decimals}f}.", d, e.price


def structure_break(v: View) -> Found:
    return _event(v, ("BOS",), "Price closed above a recent high", "Price closed below a recent low", "No recent break.")


def change(v: View) -> Found:
    return _event(v, ("CHOCH",), "The down-move was broken upwards", "The up-move was broken downwards", "No recent change.")


def sweep(v: View) -> Found:
    text = "Price dipped below a low and closed back above it", "Price poked above a high and closed back below it"
    return _event(v, ("SWEEP_LOW", "SWEEP_HIGH"), *text, "No recent sweep.")


def order_block(v: View) -> Found:
    text = "The last down candle before a break up is", "The last up candle before a break down is"
    return _event(v, ("ORDER_BLOCK",), *text, "No recent order-block candidate.")


def gap(v: View) -> Found:
    return _event(v, ("FVG",), "Price jumped up and left a gap", "Price dropped and left a gap", "No recent open gap.")


def value(v: View) -> Found:
    a = _main(v)
    if a.profile is None:
        raise Missing(A.COLLECTING, "Not enough volume history yet.")
    close = float(a.context.s.close[-1])
    if close > a.profile.value_high:
        return "Price is above where most trading happened.", D.UP, a.profile.poc
    if close < a.profile.value_low:
        return "Price is below where most trading happened.", D.DOWN, a.profile.poc
    return "Price is inside the area where most trading happened.", D.NONE, a.profile.poc


def _flow_ready(v: View, minutes: int) -> int:
    _channel(v, "trades")
    since = v.now - minutes * 60_000
    start = v.state.flow.started_ts
    if start is None or start > since:
        raise Missing(A.COLLECTING, f"Needs {minutes} minutes of trades without a break.")
    return since


def delta(v: View) -> Found:
    buy, sell = v.state.flow.window(_flow_ready(v, 15))
    total = buy + sell
    if total <= 0:
        return "No trades in the last 15 minutes.", D.NONE, None
    share = (buy - sell) / total
    d = _lean(share, 0.15)
    text = _word(d, "Buyers were more aggressive", "Sellers were more aggressive", "Buying and selling were balanced")
    return f"{text} over 15 minutes ({share:+.0%}).", d, share


def running_delta(v: View) -> Found:
    since = _flow_ready(v, 60)
    buy, sell = v.state.flow.window(since)
    total = buy + sell
    share = (buy - sell) / total if total > 0 else 0.0
    d = _lean(share, 0.1)
    return (
        _word(d, "Net buying for the last hour.", "Net selling for the last hour.", "No clear side in the last hour."),
        d,
        share,
    )


def imbalance(v: View) -> Found:
    _channel(v, "book")
    x = v.state.book.imbalance(10)
    if x is None:
        raise Missing(A.INVALID, "The order book is out of sync.")
    d = _lean(x, 0.3)
    text = _word(d, "More orders waiting to buy", "More orders waiting to sell", "Orders on both sides are similar")
    return f"{text} ({x:+.0%}). These can be cancelled at any time.", d, x


def walls(v: View) -> Found:
    _channel(v, "book")
    if not v.walls:
        return "No unusually large displayed orders.", D.NONE, None
    w = v.walls[0]
    side = "buy" if w["side"] == "bid" else "sell"
    return f"A large {side} order is shown at {w['price']}. It may be cancelled.", D.NONE, float(w["price"])


def large_trades(v: View) -> Found:
    _channel(v, "trades")
    found = v.state.flow.large_trades()
    if found is None:
        raise Missing(A.COLLECTING, "Needs 200 trades to judge what is large.")
    recent = [t for t in found[1] if t.ts >= v.now - 900_000]
    if not recent:
        return "No large trades in the last 15 minutes.", D.NONE, None
    net = sum(t.qty if t.buy else -t.qty for t in recent) / sum(t.qty for t in recent)
    d = _lean(net, 0.3)
    text = _word(d, "mostly buying", "mostly selling", "on both sides")
    return f"{len(recent)} large trades in 15 minutes, {text}.", d, net


def open_interest(v: View) -> Found:
    _channel(v, "open_interest")
    points = [p for p in v.state.open_interest if p[0] >= v.now - 3_900_000]
    if len(points) < 2 or points[-1][0] - points[0][0] < 2_700_000:
        raise Missing(A.COLLECTING, "Needs an hour of data.")
    change_ = points[-1][1] / points[0][1] - 1
    word = "opened" if change_ > 0.002 else "closed" if change_ < -0.002 else ""
    text = f"Traders {word} positions" if word else "Positions barely changed"
    return f"{text} over the last hour ({change_:+.2%}).", D.NONE, change_


def funding(v: View) -> Found:
    _channel(v, "funding")
    rate = v.state.funding_rate
    if rate is None:
        raise Missing(A.COLLECTING, "Waiting for the funding rate.")
    who = "Buyers pay sellers" if rate > 0 else "Sellers pay buyers" if rate < 0 else "Nobody pays"
    crowd = " This is high, so that side is crowded." if abs(rate) >= 0.0005 else ""
    return f"{who} {abs(rate):.4%} every 8 hours.{crowd}", D.NONE, rate


def liquidations(v: View) -> Found:
    _channel(v, "liquidations")
    recent = [x for x in v.state.liquidations if x.ts >= v.now - 3_600_000]
    if not recent:
        return "No forced closes in the last hour.", D.NONE, 0.0
    longs = sum(x.qty for x in recent if x.long)
    shorts = sum(x.qty for x in recent if not x.long)
    side = "buyers" if longs > shorts else "sellers"
    return f"{len(recent)} forced closes in the last hour, mostly {side}.", D.NONE, longs - shorts


def large_traders(v: View) -> Found:
    inst = v.state.inst
    if not inst.is_gold or inst.simulated:
        raise Missing(A.NOT_SUPPORTED, f"This weekly report does not cover {inst.name}.")
    known = [w for w in v.cot if w.known_ts <= v.now]
    if not known:
        raise Missing(A.NOT_CONNECTED, v.cot_error or "Waiting for the weekly report.")
    if v.now - known[-1].ts > 16 * 86_400_000:
        raise Missing(A.STALE, "The weekly report is more than two weeks old.")
    r = net_rank(known)
    if r is None:
        raise Missing(A.COLLECTING, "Needs a year of reports.")
    net = known[-1].funds_net
    side = "long" if net > 0 else "short"
    return f"Funds are net {side} by {abs(net):,} contracts, higher than {r:.0%} of the last 3 years.", D.NONE, r


READERS: dict[str, Callable[[View], Found]] = {
    "trend": trend, "higher_trend": higher_trend, "momentum": momentum, "volatility": volatility, "bands": bands,
    "squeeze": squeeze, "break": structure_break, "change": change, "sweep": sweep, "order_block": order_block,
    "gap": gap, "value": value, "delta": delta, "running_delta": running_delta, "imbalance": imbalance,
    "walls": walls, "large_trades": large_trades, "open_interest": open_interest, "funding": funding,
    "liquidations": liquidations, "large_traders": large_traders,
}  # fmt: skip


def read_all(v: View) -> list[Reading]:
    out = []
    for id_, group, name in CATEGORIES:
        source = "CFTC" if id_ == "large_traders" else v.state.inst.name
        try:
            text, direction, value_ = READERS[id_](v)
            out.append(Reading(id_, group, name, A.VERIFIED, text, direction, value_, source, v.now))
        except Missing as m:
            out.append(Reading(id_, group, name, m.availability, m.text, source=source))
        except Exception as error:
            out.append(
                Reading(
                    id_,
                    group,
                    name,
                    A.INVALID,
                    f"This could not be worked out ({type(error).__name__}).",
                    source=source,
                )
            )
    return out


def combine(readings: list[Reading]) -> dict[str, list[str]]:
    """One vote per group: up, down, no lean, or missing when nothing in the group could be verified."""
    out: dict[str, list[str]] = {"up": [], "down": [], "none": [], "missing": []}
    for group in GROUPS:
        usable = [r for r in readings if r.group == group and r.availability is A.VERIFIED]
        if not usable:
            out["missing"].append(group)
            continue
        score = sum((r.direction is D.UP) - (r.direction is D.DOWN) for r in usable)
        out["up" if score > 0 else "down" if score < 0 else "none"].append(group)
    return out
