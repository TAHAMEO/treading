"""Tests 20 indicators on 9 candle lengths over all years of real prices, with the app's own code.

    uv run python scripts/indicator_check.py <folder with 5-minute prices>

Every indicator gets the same stop (2 ATR) and a target just as far away. The result is what the app shows on its Indicators
screen. It is information, not a search: no idea in the app was chosen from this table.
"""

from __future__ import annotations

import json
import sys
from concurrent.futures import ProcessPoolExecutor
from dataclasses import replace
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from long_check import candles

from marketmind.core.instruments import INSTRUMENTS
from marketmind.core.types import TIMEFRAMES
from marketmind.features import volatility
from marketmind.features.indicators import INDICATORS
from marketmind.research import indicators
from marketmind.strategy.signals import Context

MARKETS = {"gold": (("XAUUSD", "XAUUSD"),), "crypto": (("BTCUSDT", "BTC-PERP"), ("ETHUSDT", "ETH-PERP"))}
TIMES = [t for t in TIMEFRAMES if t != "1m"]


def one(job: tuple[Path, str, str, str]) -> dict[str, list[tuple[int, float, float]]]:
    folder, file, symbol, timeframe = job
    bars = candles(np.load(folder / f"{file}.npy"), timeframe)
    s = volatility.to_series(bars)
    ctx = Context(s, volatility.compute(s), [], TIMEFRAMES[timeframe])
    costs = INSTRUMENTS[symbol].costs
    zero = Decimal(0)
    free = replace(costs, fee_bps=zero, slippage=zero, assumed_spread=zero, holding_bps_per_8h=zero)
    out = {}
    for name in INDICATORS:
        before = {t.entry_index: t.r for t in indicators.trades(ctx, name, free)}
        found = indicators.trades(ctx, name, costs)
        out[name] = [(int(s.ts[t.entry_index]), t.r, before.get(t.entry_index, np.nan)) for t in found]
    return out


def cell(rows: list[tuple[int, float, float]]) -> dict[str, Any]:
    x = np.array(rows)
    r = x[:, 1]
    month = (x[:, 0] // (30.44 * 86_400_000)).astype(int)
    _, k = np.unique(month, return_inverse=True)
    total, count = np.bincount(k, r), np.bincount(k)
    draw = np.random.default_rng(1).integers(0, len(total), (4000, len(total)))
    low, high = np.quantile(total[draw].sum(axis=1) / count[draw].sum(axis=1), [0.025, 0.975])
    verdict = "TOO_FEW" if len(r) < 100 else "EARNED" if low > 0 else "LOST" if high < 0 else "UNCLEAR"
    return {
        "trades": len(r), "win_rate": round(float((r > 0).mean()), 4), "mean_r": round(float(r.mean()), 4),
        "low": round(float(low), 4), "high": round(float(high), 4),
        "before_costs": round(float(np.nanmean(x[:, 2])), 4), "verdict": verdict,
    }  # fmt: skip


def main() -> None:
    folder = Path(sys.argv[1])
    jobs = [(folder, file, symbol, t) for t in TIMES for pairs in MARKETS.values() for file, symbol in pairs]
    with ProcessPoolExecutor(4) as pool:
        found = dict(zip([(j[1], j[3]) for j in jobs], pool.map(one, jobs), strict=True))
    result: dict[str, Any] = {"made": datetime.now(UTC).strftime("%Y-%m-%d"), "times": TIMES, "markets": {}}
    for group, pairs in MARKETS.items():
        years = [np.load(folder / f"{file}.npy", mmap_mode="r")[[0, -1], 0] for file, _ in pairs]
        result["markets"][group] = {
            "from_ts": int(max(y[0] for y in years)), "to_ts": int(min(y[1] for y in years)),
            "table": {
                name: {t: cell([r for file, _ in pairs for r in found[file, t][name]]) for t in TIMES} for name in INDICATORS
            },
        }  # fmt: skip
        cells = [c for row in result["markets"][group]["table"].values() for c in row.values()]
        print(
            group,
            sum(c["trades"] for c in cells),
            "trades",
            {v: sum(c["verdict"] == v for c in cells) for v in ("EARNED", "UNCLEAR", "LOST", "TOO_FEW")},
        )
        for name, row in result["markets"][group]["table"].items():
            print(f"  {name:14}", " ".join(f"{t}:{c['win_rate']:.0%}{c['mean_r']:+.2f}" for t, c in row.items()))
    indicators.CHECK.write_text(json.dumps(result, separators=(",", ":")) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
