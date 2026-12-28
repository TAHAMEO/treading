"""Structured logs, recent-line memory and crash reports. Secrets are never logged."""

from __future__ import annotations

import json
import logging
import platform
import re
import sys
import traceback
from collections import deque
from logging.handlers import RotatingFileHandler
from pathlib import Path

from marketmind import __version__
from marketmind.core.clock import now_ms

RECENT: deque[str] = deque(maxlen=200)
_SECRET = re.compile(r"(?i)(password|passwd|secret|token|api[_-]?key)(\W{0,4})([^\s,;\"'}]+)")


def redact(text: str) -> str:
    return _SECRET.sub(r"\1\2[hidden]", text)


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        row = {
            "ts": now_ms(),
            "level": record.levelname,
            "where": record.name,
            "msg": redact(record.getMessage()),
        }
        cid = getattr(record, "cid", None)
        if cid:
            row["cid"] = cid
        if record.exc_info:
            row["error"] = redact("".join(traceback.format_exception(*record.exc_info)))
        return json.dumps(row, ensure_ascii=False)


class MemoryHandler(logging.Handler):
    def emit(self, record: logging.LogRecord) -> None:
        RECENT.append(self.format(record))


def setup_logging(folder: Path) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    root = logging.getLogger("marketmind")
    root.setLevel(logging.INFO)
    root.propagate = False
    for handler in list(root.handlers):
        root.removeHandler(handler)
        handler.close()
    file_handler = RotatingFileHandler(folder / "marketmind.log", maxBytes=5_000_000, backupCount=3, encoding="utf-8")
    for h in (file_handler, MemoryHandler()):
        h.setFormatter(JsonFormatter())
        root.addHandler(h)


def write_crash_report(folder: Path, where: str, error: BaseException) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"crash-{now_ms()}.json"
    report = {
        "where": where,
        "error": redact("".join(traceback.format_exception(error))),
        "version": __version__,
        "python": sys.version,
        "system": platform.platform(),
        "recent_log": list(RECENT),
    }
    path.write_text(json.dumps(report, indent=1, ensure_ascii=False), encoding="utf-8")
    return path
