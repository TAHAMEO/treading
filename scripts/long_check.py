"""The long check: every idea on years of real prices it never learned from, with the app's own code.

    uv run python scripts/long_check.py <folder with 5-minute prices>

The programs in docs/plan/lab whose names start with "get" fill the folder from free sources. The result is saved in
marketmind/research/long_check.json, which the app shows. Gold counts from 2019 and Bitcoin and Ether from 2022, because the
scorer learned from the years before that. The rules, dates and pass marks were written down before the result was known: see
docs/plan/RESEARCH.md, section 6.
"""

from __future__ import annotations

import json
import sys
from concurrent.futures import ProcessPoolExecutor
from dataclasses import asdict, replace
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import numpy as np

from marketmind.core.instruments import INSTRUMENTS
from marketmind.core.types import TIMEFRAMES, Bar
from marketmind.features.volatility import Series, to_series
from marketmind.research import backtest, stats
from marketmind.strategy.score import FRAMES
from marketmind.strategy.signals import STRATEGIES, Params, Strategy

OUT = Path(__file__).resolve().parent.parent / "marketmind/research/long_check.json"
WARM_UP = 420 * TIMEFRAMES["1d"]


def at(year: int) -> int:
    return int(datetime(year, 1, 1, tzinfo=UTC).timestamp() * 1000)


# Group, price file, first year that counts, whose costs.
MARKETS = (
    ("gold_broker", "XAUUSD", 2019, "XAUUSD"),
    ("gold_okx", "XAUUSD", 2019, "XAU-PERP"),
    ("crypto", "BTCUSDT", 2022, "BTC-PERP"),
    ("crypto", "ETHUSDT", 2022, "ETH-PERP"),
)
Found = list[tuple[int, int, float, int, str]]
"""Entry time, exit time, result in R, candle minutes, long or short."""


def candles(rows: Any, timeframe: str) -> list[Bar]:
    step = TIMEFRAMES[timeframe]
    k = (rows[:, 0] // step).astype(np.int64)
    first = np.concatenate(([0], np.flatnonzero(np.diff(k)) + 1))
    last = np.append(first[1:], len(rows)) - 1
    table = np.column_stack([rows[first, 1], np.maximum.reduceat(rows[:, 2], first), np.minimum.reduceat(rows[:, 3], first),
                             rows[last, 4], np.add.reduceat(rows[:, 5], first)])  # fmt: skip
    return [Bar(int(t) * step, *row) for t, row in zip(k[first], table.tolist(), strict=True)]


def one_at_a_time(found: Found) -> Found:
    out, free = Found(), 0
    for t in sorted(found, key=lambda t: (t[0], t[3])):
        if t[0] >= free:
            out.append(t)
            free = t[1]
    return out


def trades(s: Strategy, contexts: dict[str, backtest.Context], since: int, filtered: bool) -> Found:
    fn, found = s.signals if filtered else s.without_filter, Found()
    joint = len(s.choices) == 1
    for timeframe in s.timeframes:
        ctx = contexts[timeframe]
        ts, step = ctx.s.ts, TIMEFRAMES[timeframe]
        signals = [x for x in fn(ctx, s.choices[0] if joint else Params()) if ts[x.index] + step >= since]
        # Breakouts share one place per market over all candle lengths, so each is first worked out by itself.
        groups = [[x] for x in signals] if joint else [signals]
        for t in (t for g in groups for t in backtest.simulate(ctx, g, ctx.costs)):
            found.append((int(ts[t.entry_index]), int(ts[t.exit_index]) + step, t.r, step // 60_000, t.side.value))
    return one_at_a_time(found) if joint else sorted(found)


def market(job: tuple[Path, tuple[str, str, int, str]]) -> dict[str, tuple[Found, Found]]:
    folder, (_, file, year, costs) = job
    rows = np.load(folder / f"{file}.npy")
    rows = rows[rows[:, 0] >= at(year) - WARM_UP]
    frames: dict[str, Series] = {f: to_series(candles(rows, f)) for f in FRAMES}
    contexts = {
        t: replace(backtest.make_context(candles(rows, t), t, frames), costs=INSTRUMENTS[costs].costs)
        for t in ("15m", "1h", "2h", "3h", "4h")
    }
    return {s.id: (trades(s, contexts, at(year), True), trades(s, contexts, at(year), False)) for s in STRATEGIES.values()}


def summary(found: Found) -> dict[str, Any]:
    r = np.array([t[2] for t in found])
    s = asdict(stats.summarise(r.tolist()))
    # Trades of one month move together, so whole months are drawn, not single trades. This makes the range honest and wider.
    month = np.array([datetime.fromtimestamp(t[0] / 1000, UTC).strftime("%Y%m") for t in found])
    parts = np.array([(r[month == m].sum(), (month == m).sum()) for m in np.unique(month)])
    draw = parts[np.random.default_rng(1).integers(0, len(parts), (10_000, len(parts)))].sum(axis=1)
    s["low"], s["high"] = (float(x) for x in np.quantile(draw[:, 0] / draw[:, 1], [0.025, 0.975]))
    s["average_win"], s["average_loss"] = float(r[r > 0].mean()), float(r[r <= 0].mean())
    run = longest = 0
    for x in r:
        run = run + 1 if x <= 0 else 0
        longest = max(longest, run)
    keep = ("win_rate", "mean_r", "low", "high", "profit_factor", "average_win", "average_loss", "worst_drop_r")
    return {"trades": int(s["trades"]), "losing_run": longest, **{k: round(float(s[k]), 4) for k in keep}}


def small(found: Found) -> dict[str, Any]:
    r = np.array([t[2] for t in found])
    return {"trades": len(r), "win_rate": round(float((r > 0).mean()), 4), "mean_r": round(float(r.mean()), 4)}


def recent(every: Found) -> dict[str, Any]:
    """Every result since all three markets count, in order, for the picture of what a year could look like."""
    rows = [t for t in every if t[0] >= at(2022)]
    years = (rows[-1][0] - at(2022)) / (365.25 * TIMEFRAMES["1d"]) if rows else 1
    return {"results": [round(t[2], 2) for t in rows], "per_year": round(len(rows) / years, 1)}


def main() -> None:
    with ProcessPoolExecutor(4) as pool:
        found = list(pool.map(market, [(Path(sys.argv[1]), m) for m in MARKETS]))
    until = datetime.fromtimestamp(np.load(Path(sys.argv[1]) / "BTCUSDT.npy")[-1, 0] / 1000, UTC).strftime("%Y-%m")
    result: dict[str, Any] = {"made": datetime.now(UTC).strftime("%Y-%m-%d"), "until": until, "ideas": {}}
    for s in STRATEGIES.values():
        by_group: dict[str, Found] = {}
        plain = Found()
        for (group, *_), part in zip(MARKETS, found, strict=True):
            by_group[group] = sorted(by_group.get(group, []) + part[s.id][0])
            plain += part[s.id][1] if group != "gold_okx" else []
        every = sorted(by_group["gold_broker"] + by_group["crypto"])
        years = [(y, [t for t in every if at(y) <= t[0] < at(y + 1)]) for y in range(2019, 2027)]
        result["ideas"][s.id] = {
            "all": summary(every), "without_filter": summary(sorted(plain)), "filter": s.filter_name,
            "groups": {g: summary(f) for g, f in by_group.items()},
            "sides": {side: small([t for t in every if t[4] == side]) for side in ("long", "short")},
            "timeframes": {t: small(f) for t in s.timeframes if (f := [x for x in every if x[3] * 60_000 == TIMEFRAMES[t]])},
            "years": [{"year": y, **small(f)} for y, f in years if f],
            **recent(every if len(s.choices) == 1 else []),
        }  # fmt: skip
        a = result["ideas"][s.id]
        for name, x in (("all", a["all"]), ("unfiltered", a["without_filter"]), *a["groups"].items()):
            print(f"{s.id:17} {name:12}", *(f"{k} {v}" for k, v in x.items()))
    OUT.write_text(json.dumps(result, separators=(",", ":")) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
