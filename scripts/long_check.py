"""The long check: every idea on 13 markets and up to nine years of prices, with the app's own test code.

    uv run python scripts/long_check.py <folder for the downloaded prices>

Prices are Binance's free public files. The result is saved in marketmind/research/long_check.json, which the app shows.
The trend idea was chosen on the prices before `UNSEEN`, so only later prices, and the ten markets never used for choosing,
count for it. The plan was written before the result was known: see docs/plan/RESEARCH.md, section 4c.
"""

from __future__ import annotations

import io
import json
import sys
import zipfile
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor
from dataclasses import asdict, replace
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

import httpx
import numpy as np

from marketmind.core.instruments import INSTRUMENTS, CostModel
from marketmind.core.types import TIMEFRAMES, Bar
from marketmind.research import backtest, stats
from marketmind.strategy.signals import STRATEGIES

OUT = Path(__file__).resolve().parent.parent / "marketmind/research/long_check.json"
HOUR = TIMEFRAMES["1h"]
WARM_UP = 70 * TIMEFRAMES["1d"]
MONTHS = [f"{y}-{m:02}" for y in range(2017, 2027) for m in range(1, 13) if "2017-08" <= f"{y}-{m:02}" <= "2026-11"]


def at(year: int) -> int:
    return int(datetime(year, 1, 1, tzinfo=UTC).timestamp() * 1000)


# The ten others are the oldest dollar listings, taken by age and not by how well they did.
UNSEEN = {"PAXG": at(2023), "BTC": at(2022), "ETH": at(2022)}
MARKETS = [*UNSEEN, "BNB", "NEO", "LTC", "QTUM", "ADA", "XRP", "XLM", "TRX", "ETC", "IOTA"]
CRYPTO = INSTRUMENTS["BTC-PERP"].costs
PERCENT = replace(CRYPTO, fee_bps=Decimal("6.5"), slippage=Decimal(0), assumed_spread=Decimal(0))


def costs_of(market: str) -> CostModel:
    return {"PAXG": INSTRUMENTS["XAUUSD"].costs, "BTC": CRYPTO, "ETH": CRYPTO}.get(market, PERCENT)


def download(folder: Path, market: str) -> None:
    file = folder / f"{market}USDT.npy"
    if file.exists():
        return

    def month(name: str) -> list[tuple[float, ...]]:
        pair = f"{market}USDT"
        r = httpx.get(f"https://data.binance.vision/data/spot/monthly/klines/{pair}/1h/{pair}-1h-{name}.zip", timeout=40)
        if r.status_code == 404:
            return []
        r.raise_for_status()
        with zipfile.ZipFile(io.BytesIO(r.content)) as z:
            lines = [x.split(",") for x in z.read(z.namelist()[0]).decode().splitlines()]
        # Files from 2025 on give the time in microseconds.
        times = [(int(x[0]), x) for x in lines if x[0].isdigit()]
        return [(t // 1000 if t > 1e14 else t, *map(float, x[1:6])) for t, x in times]

    with ThreadPoolExecutor(8) as pool:
        rows = np.array([r for m in pool.map(month, MONTHS) for r in m])
    np.save(file, rows[np.unique(rows[:, 0], return_index=True)[1]])


def candles(rows: Any, hours: int) -> list[Bar]:
    groups = np.split(rows, np.flatnonzero(np.diff(rows[:, 0] // (hours * HOUR))) + 1)
    return [
        Bar(int(g[0, 0]), float(g[0, 1]), float(g[:, 2].max()), float(g[:, 3].min()), float(g[-1, 4]), float(g[:, 5].sum()))
        for g in groups if len(g) == hours
    ]  # fmt: skip


def one(job: tuple[Path, str]) -> dict[str, list[tuple[int, float]]]:
    """For each idea and candle length: (time of entry, result in R) on prices that were not used to choose anything."""
    folder, market = job
    rows, costs = np.load(folder / f"{market}USDT.npy"), costs_of(market)
    out = {}
    for hours, timeframe in ((1, "1h"), (4, "4h")):
        shared = backtest.Shared(candles(rows, hours), timeframe)
        for s in STRATEGIES.values():
            if timeframe not in s.timeframes:
                continue
            if len(s.choices) == 1:
                start = UNSEEN.get(market, 0)
                fresh = backtest.make_context(candles(rows[rows[:, 0] >= start - WARM_UP], hours), timeframe)
                found = backtest.simulate(fresh, s.signals(fresh, s.choices[0]), costs)
                times = fresh.s.ts
                found = [t for t in found if times[t.entry_index] >= start]
            else:
                found, times = shared.walk(s.signals, costs).unseen, shared.ctx.s.ts
            out[f"{s.id}|{timeframe}"] = [(int(times[t.entry_index]), t.r) for t in found]
    return out


def summary(trades: list[tuple[int, float]]) -> dict[str, Any]:
    r = np.array([x for _, x in trades])
    s = asdict(stats.summarise(r.tolist()))
    # Crypto markets move together, so whole months are drawn, not single trades. This makes the range honest and wider.
    month = np.array([datetime.fromtimestamp(t / 1000, UTC).strftime("%Y%m") for t, _ in trades])
    parts = np.array([(r[month == m].sum(), (month == m).sum()) for m in np.unique(month)])
    draw = parts[np.random.default_rng(1).integers(0, len(parts), (10_000, len(parts)))].sum(axis=1)
    s["low"], s["high"] = (float(x) for x in np.quantile(draw[:, 0] / draw[:, 1], [0.025, 0.975]))
    s["average_win"], s["average_loss"] = float(r[r > 0].mean()), float(r[r <= 0].mean())
    keep = ("trades", "win_rate", "mean_r", "low", "high", "profit_factor", "average_win", "average_loss", "worst_drop_r")
    return {k: round(float(s[k]), 4) if k != "trades" else int(s[k]) for k in keep}


def by_year(trades: list[tuple[int, float]]) -> list[tuple[int, float, int]]:
    out = []
    for y in range(2018, 2027):
        r = [x for t, x in trades if at(y) <= t < at(y + 1)]
        if r:
            out.append((y, round(float(np.mean(r)), 4), len(r)))
    return out


def main() -> None:
    folder = Path(sys.argv[1])
    folder.mkdir(parents=True, exist_ok=True)
    for m in MARKETS:
        download(folder, m)
    with ProcessPoolExecutor(3) as pool:
        found = dict(zip(MARKETS, pool.map(one, [(folder, m) for m in MARKETS]), strict=True))
    result: dict[str, Any] = {"made": datetime.now(UTC).strftime("%Y-%m-%d"), "until": MONTHS[-1], "ideas": {}}
    for key in found["BTC"]:
        every = sorted(t for m in MARKETS for t in found[m][key])
        result["ideas"][key] = {
            "all": summary(every),
            "groups": {
                "Gold": summary(found["PAXG"][key]),
                "Bitcoin and Ether": summary(sorted(found["BTC"][key] + found["ETH"][key])),
                "Ten other coins": summary(sorted(t for m in MARKETS[3:] for t in found[m][key])),
            },
            "markets_up": sum(bool(sum(r for _, r in found[m][key]) > 0) for m in MARKETS),
            "markets": len(MARKETS),
            "years": by_year(every),
        }  # fmt: skip
        a = result["ideas"][key]["all"]
        print(key, a, result["ideas"][key]["markets_up"], result["ideas"][key]["groups"]["Gold"]["mean_r"])
    OUT.write_text(json.dumps(result, indent=1) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
