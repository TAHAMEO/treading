"""Runs every check, several at a time, and prints one table. Used by check.sh and check.ps1.

--quick leaves out the browser tests. --seed N fixes the test order. --e2e-only runs just the browser tests.
"""

from __future__ import annotations

import argparse
import os
import random
import re
import shutil
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
WEB = ROOT / "ui" / "web"
# Money code must be covered most. (lines and branches together, in %)
COVERAGE = {
    "ledger/ledger.py": 95, "risk/gate.py": 95, "risk/sizing.py": 95, "paper/broker.py": 95, "paper/fills.py": 95,
    "engine/commands.py": 90, "features/orderflow.py": 90, "features/structure.py": 90, "features/volatility.py": 90,
    "strategy/signals.py": 90, "book/sync.py": 90, "evidence/readings.py": 85, "research/backtest.py": 90,
    "research/stats.py": 88, "api/server.py": 85, "api/views.py": 85, "data/okx.py": 75, "data/mt5_readonly.py": 75,
    "strategy/score.py": 95, "features/indicators.py": 95, "research/indicators.py": 95, "engine/plan.py": 90,
    "engine/insight.py": 90, "risk/report.py": 95, "research/journal.py": 92, "research/prediction.py": 95,
    "data/binance.py": 92,
    "news/feeds.py": 90, "news/tone.py": 95, "engine/desk.py": 90, "strategy/high_win.py": 95, "features/newer.py": 95,
    "features/trees.py": 95, "api/desk_views.py": 90,
    "engine/forecasts.py": 95, "engine/shadow.py": 92, "engine/registry.py": 95, "engine/challenge.py": 95,
    "engine/backup.py": 92, "engine/keeper.py": 92, "engine/duties.py": 90, "engine/today.py": 92, "engine/assistant.py": 92,
    "engine/store.py": 92, "api/record_views.py": 92, "api/reports.py": 95, "core/pdf.py": 95, "data/local_ai.py": 90,
    "research/percent.py": 95, "research/three_way.py": 92,
}  # fmt: skip


def tool(name: str) -> str:
    return shutil.which(name) or name


def run(name: str, args: list[str], cwd: Path, env: dict[str, str] | None = None) -> tuple[str, bool, float, str]:
    start = time.time()
    p = subprocess.run([tool(args[0]), *args[1:]], cwd=cwd, capture_output=True, text=True, encoding="utf-8",
                       errors="replace", env={**os.environ, **(env or {})})  # fmt: skip
    return name, p.returncode == 0, time.time() - start, p.stdout + p.stderr


def coverage_gaps() -> list[str]:
    p = subprocess.run(
        [sys.executable, "-m", "coverage", "report", "--precision=1"], cwd=ROOT, capture_output=True, text=True
    )
    found = {m[1].replace("\\", "/"): float(m[2]) for m in re.finditer(r"^marketmind[\\/](\S+).*?([\d.]+)%$", p.stdout, re.M)}
    return [f"{f}: {found.get(f, 0)}% is below {need}%" for f, need in COVERAGE.items() if found.get(f, 0) < need]


def main() -> int:
    a = argparse.ArgumentParser()
    a.add_argument("--quick", action="store_true")
    a.add_argument("--e2e-only", action="store_true")
    a.add_argument("--seed", type=int, default=random.randrange(10**6))
    o = a.parse_args()
    py = sys.executable
    parts = [
        ("Python style", [py, "-m", "ruff", "check", "."], ROOT),
        ("Python format", [py, "-m", "ruff", "format", "--check", "."], ROOT),
        ("Python types", [py, "-m", "mypy"], ROOT),
        ("Unsafe code scan", [py, "-m", "bandit", "-q", "-r", "marketmind", "-c", "pyproject.toml"], ROOT),
        ("Known holes, Python", [py, "-m", "pip_audit", "--skip-editable", "--progress-spinner", "off"], ROOT),
        ("Unused packages", [py, "-m", "deptry", "."], ROOT),
        ("Unused code", [py, "-m", "vulture"], ROOT),
        ("Leaked secrets", [py, "scripts/secrets_scan.py"], ROOT),
        ("Screen types", ["npx", "tsc", "--noEmit"], WEB),
        ("Screen style", ["npx", "eslint", "."], WEB),
        ("Screen unit tests", ["npx", "vitest", "run"], WEB),
        ("Unused screen code", ["npx", "knip"], WEB),
        ("Known holes, screens", ["npm", "audit", "--audit-level=moderate"], WEB),
        ("One file is current", [py, "scripts/build_single_file.py", "--check"], ROOT),
        ("Screens built from source", [py, "scripts/web_is_current.py"], ROOT),
    ]
    tests = ("Python tests", [py, "-m", "pytest", "-n", "3", "--cov", "-p", "randomly", f"--randomly-seed={o.seed}"], ROOT)
    e2e = ("Browser and accessibility", ["npx", "playwright", "test", "--trace", "off", "--reporter=line"], WEB)
    print(f"Test order seed: {o.seed}", flush=True)
    rows: list[tuple[str, bool, float, str]] = []
    if not o.e2e_only:
        with ThreadPoolExecutor(4) as pool:
            rows += pool.map(lambda x: run(*x), [tests, *parts])
        gaps = coverage_gaps()
        rows.append(("Test coverage", not gaps, 0, "\n".join(gaps)))
    if not o.quick:
        rows.append(run(*e2e))
    for name, ok, _, text in rows:
        if not ok:
            print(f"\n===== {name} =====\n{text[-6000:]}")
    print()
    for name, ok, took, text in rows:
        count = re.findall(r"(\d+ passed[^\n]*?|Tests +\d+ passed)", text)
        print(f"{'ok  ' if ok else 'FAIL'}  {name:28} {took:6.1f}s  {count[-1].strip() if count else ''}")
    return 0 if all(r[1] for r in rows) else 1


if __name__ == "__main__":
    raise SystemExit(main())
