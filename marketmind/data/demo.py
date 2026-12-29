"""Practice feed: made-up gold prices, so the app can be learned with no internet and no account."""

from __future__ import annotations

import asyncio

import numpy as np

from marketmind.core.clock import now_ms
from marketmind.core.types import TIMEFRAMES, Bar, Liquidation, Trade
from marketmind.engine.market import MarketState

MINUTES = 60 * 24 * 130
TICK = 0.1


class DemoFeed:
    def __init__(self, state: MarketState, seed: int = 7) -> None:
        self.state = state
        self.rng = np.random.default_rng(seed)
        self.price = 3500.0
        self.heat_level = 0.0
        self.drift = 0.0
        self.trade_id = 0
        self.seq = 0
        self.oi = 32_000.0
        self.big: dict[float, float] = {}

    def build_history(self, now: int) -> None:
        """Minute prices with calm and busy spells, grouped into every candle size."""
        n = MINUTES
        shocks = self.rng.normal(0, 1, (n, 3))
        level, drift = np.empty(n), np.empty(n)
        a = b = 0.0
        for i in range(n):
            a = 0.998 * a + 0.05 * shocks[i, 0]
            b = 0.995 * b + 0.006 * shocks[i, 1]
            level[i], drift[i] = a, b
        size = 0.45 * np.exp(np.clip(level, -1.6, 1.6))
        closes = np.maximum(3500 + np.cumsum(shocks[:, 2] * size + drift * size * 0.6), 500)
        closes = closes - closes[-1] + 3500 if closes.min() - closes[-1] > -2500 else closes
        opens = np.concatenate(([closes[0]], closes[:-1]))
        wick = np.abs(self.rng.normal(0, 0.35, (n, 2))) * size[:, None]
        highs = np.maximum(opens, closes) + wick[:, 0]
        lows = np.minimum(opens, closes) - wick[:, 1]
        volumes = self.rng.gamma(2.0, 20.0, n) * (0.5 + size)
        first = now - now % 60_000 - n * 60_000
        times = first + np.arange(n) * 60_000
        rounded = [np.round(x, 1) for x in (opens, highs, lows, closes)]
        for name, step in TIMEFRAMES.items():
            groups = times // step
            starts = np.flatnonzero(np.concatenate(([True], groups[1:] != groups[:-1])))
            starts = starts[-(6000 if name == "30m" else 1000) :]
            ends = np.append(starts[1:], n)
            bars = [
                Bar(
                    int(groups[s] * step), float(rounded[0][s]), float(rounded[1][s:e].max()),
                    float(rounded[2][s:e].min()), float(rounded[3][e - 1]), float(volumes[s:e].sum()),
                    closed=int(groups[s] * step + step) <= now,
                )
                for s, e in zip(starts, ends, strict=True)
            ]  # fmt: skip
            if times[starts[0]] % step:
                bars = bars[1:]
            self.state.merge_bars(name, bars, now)
        self.price = float(rounded[3][-1])
        self.heat_level = float(np.clip(level[-1], -1.6, 1.6))
        for i in range(100):
            self.oi += float(self.rng.normal(0, 25))
            self.state.open_interest.append((now - (100 - i) * 300_000, self.oi))
        self._build_flow(now)

    def _build_flow(self, now: int) -> None:
        rows = [b for b in self.state.bars["1m"] if b.closed][-180:]
        for b in rows:
            lean = 0.5 + 0.25 * np.tanh((b.close - b.open) * 2)
            for k in range(8):
                self.trade_id += 1
                price = float(np.round(self.rng.uniform(b.low, b.high), 1))
                self.state.flow.add(
                    Trade(self.trade_id, b.ts + k * 7000, price, b.volume / 8, bool(self.rng.random() < lean))
                )
            if self.rng.random() < 0.06:
                down = b.close < b.open
                self.state.liquidations.append(
                    Liquidation(b.ts + 30_000, b.low if down else b.high, float(self.rng.gamma(2, 15)), down)
                )

    def step(self, now: int) -> None:
        """One quarter second of made-up market."""
        rng, state = self.rng, self.state
        self.heat_level = float(np.clip(0.9995 * self.heat_level + 0.025 * rng.normal(), -1.6, 1.6))
        self.drift = 0.999 * self.drift + 0.003 * float(rng.normal())
        size = 0.45 * float(np.exp(self.heat_level)) / 15.5
        self.price = max(self.price + size * (float(rng.normal()) + 0.6 * self.drift), 500.0)
        mid = round(self.price, 1)
        self._book(mid, now)
        self._close_bars(now)
        for _ in range(int(rng.poisson(1.2))):
            self.trade_id += 1
            buy = bool(rng.random() < 0.5 + 0.2 * np.tanh(self.drift * 5))
            qty = float(np.round(rng.lognormal(0.5, 1.1), 2)) + 0.01
            t = Trade(self.trade_id, now, round(mid + (0.1 if buy else -0.1), 1), qty, buy)
            if state.flow.add(t):
                state.trade_into_bars(t)
        if rng.random() < 0.004:
            down = self.drift < 0
            state.liquidations.append(Liquidation(now, mid, float(rng.gamma(2, 15)), down))
        for channel in ("trades", "open_interest", "funding", "liquidations"):
            state.ok_ts[channel] = now
        if not state.open_interest or now - state.open_interest[-1][0] >= 60_000:
            self.oi += float(rng.normal(0, 12))
            state.open_interest.append((now, self.oi))
        state.funding_rate = 0.0001
        state.funding_next_ts = now - now % 28_800_000 + 28_800_000

    def _book(self, mid: float, now: int) -> None:
        rng = self.rng
        if rng.random() < 0.02:
            self.big[round(mid + float(rng.choice([-1, 1])) * float(rng.integers(8, 40)) * TICK, 1)] = float(
                rng.uniform(250, 600)
            )
        self.big = {p: s for p, s in self.big.items() if 0.25 < abs(p - mid) < 6 and rng.random() > 0.002}
        sizes = rng.gamma(2.0, 6.0, (2, 60)) * (0.4 + np.minimum(np.arange(60), 20) / 20)
        sides = [
            [(round(mid + sign * (k + 1) * TICK, 1), float(np.round(sizes[row, k], 2)) + 0.01) for k in range(60)]
            for row, sign in ((0, -1), (1, 1))
        ]
        bids, asks = ([(p, s + self.big.get(p, 0.0)) for p, s in side] for side in sides)
        self.seq += 1
        self.state.book.snapshot(self.seq, now, bids, asks)
        self.state.quote_from_book()

    def _close_bars(self, now: int) -> None:
        for name, step in TIMEFRAMES.items():
            rows = self.state.bars[name]
            last = rows[-1]
            if now >= last.ts + step:
                rows[-1] = Bar(last.ts, last.open, last.high, last.low, last.close, last.volume, closed=True)
                start = now - now % step
                fill = last.ts + step
                while fill < start:
                    rows.append(Bar(fill, last.close, last.close, last.close, last.close, 0.0, closed=True))
                    fill += step
                price = round(self.price, 1)
                rows.append(Bar(start, last.close, max(last.close, price), min(last.close, price), price, 0.0, closed=False))
                self.state.bars_ok_ts[name] = now

    async def run(self) -> None:
        self.build_history(now_ms())
        self.state.connected = True
        self.state.message = "Practice data is running."
        while True:
            self.step(now_ms())
            await asyncio.sleep(0.25)
