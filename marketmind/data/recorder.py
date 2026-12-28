"""Optional recording of trades and order-book tops to hourly Parquet files. Off unless the owner turns it on."""

from __future__ import annotations

import logging
import shutil
from pathlib import Path
from typing import Any

import pyarrow as pa
import pyarrow.parquet as pq

from marketmind.engine.market import MarketState

log = logging.getLogger("marketmind.recorder")
MIN_FREE = 5 * 1024**3
DEPTH = 20
FLUSH_MS = 60_000


class Recorder:
    def __init__(self, folder: Path) -> None:
        self.folder = folder
        self.rows: dict[tuple[str, str], list[dict[str, Any]]] = {}
        self.last_trade: dict[str, int] = {}
        self.last_flush = 0
        self.problem = ""

    def sample(self, state: MarketState, now: int) -> None:
        symbol = state.inst.symbol
        since = self.last_trade.get(symbol, state.flow.last_id)
        trades = [t for t in state.flow.trades if t.id > since]
        self.rows.setdefault((symbol, "trades"), []).extend(
            {"id": t.id, "ts": t.ts, "price": t.price, "qty": t.qty, "buy": t.buy} for t in trades
        )
        self.last_trade[symbol] = state.flow.last_id
        top = state.book.top(DEPTH)
        if top:
            row: dict[str, Any] = {"ts": now, "seq": state.book.seq}
            for name, side in zip(("bid", "ask"), top, strict=True):
                row[f"{name}_price"] = [p for p, _ in side]
                row[f"{name}_size"] = [s for _, s in side]
            self.rows.setdefault((symbol, "book"), []).append(row)

    def flush(self, now: int) -> None:
        """Each flush is a new small file, written aside and then renamed, so a crash cannot damage old data."""
        if not any(self.rows.values()):
            return
        self.folder.mkdir(parents=True, exist_ok=True)
        if shutil.disk_usage(self.folder).free < MIN_FREE:
            self.problem = "Recording paused: less than 5 GB of disk space is free."
            self.rows.clear()
            return
        try:
            for (symbol, kind), rows in self.rows.items():
                if rows:
                    target = self.folder / symbol / kind
                    target.mkdir(parents=True, exist_ok=True)
                    part = target / f"{now}.tmp"
                    pq.write_table(pa.Table.from_pylist(rows), part, compression="zstd")
                    part.replace(target / f"{now}.parquet")
            self.problem = ""
        except OSError as error:
            self.problem = f"Recording failed: {error.strerror or 'disk error'}."
            log.warning("recorder: %s", error)
        self.rows.clear()
        self.last_flush = now

    def usage(self) -> dict[str, Any]:
        files = list(self.folder.rglob("*.parquet")) if self.folder.exists() else []
        return {"files": len(files), "bytes": sum(f.stat().st_size for f in files), "problem": self.problem}
