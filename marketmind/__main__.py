"""Start the app: marketmind    The Claude connection: marketmind mcp    Put a backup back: marketmind restore"""

from __future__ import annotations

import argparse
import getpass
import os
import shutil
import socket
import sqlite3
import subprocess  # nosec B404
import sys
import threading
import time
import webbrowser
from pathlib import Path

import httpx


def data_folder() -> Path:
    if sys.platform == "win32":
        return Path(os.environ.get("LOCALAPPDATA", Path.home())) / "MarketMind" / "data"
    return Path.home() / ".marketmind"


def already_running(url: str) -> bool:
    try:
        return "instruments" in httpx.get(f"{url}/api/overview", timeout=3, trust_env=False).json()
    except (httpx.HTTPError, ValueError):
        return False


def open_window(url: str) -> None:
    """A clean app window in Edge or Chrome when there is one, otherwise the normal browser."""
    folders = [os.environ.get(k, "") for k in ("PROGRAMFILES(X86)", "PROGRAMFILES", "LOCALAPPDATA")]
    names = ("Microsoft/Edge/Application/msedge.exe", "Google/Chrome/Application/chrome.exe")
    found = [str(Path(f) / n) for n in names for f in folders if f and (Path(f) / n).exists()]
    found += [p for p in map(shutil.which, ("google-chrome", "chromium", "microsoft-edge")) if p]
    if found:
        subprocess.Popen([found[0], f"--app={url}", "--window-size=1440,920"])  # noqa: S603  # nosec B603
    else:
        webbrowser.open(url)


def _open_when_ready(url: str) -> None:
    for _ in range(600):
        if already_running(url):
            open_window(url)
            return
        time.sleep(0.1)


def copies(mode: str, folder: Path, file: Path | None, url: str) -> None:
    """Works without the app, so damaged records can be replaced even when the app does not start."""
    from marketmind.core.clock import now_ms
    from marketmind.engine import backup

    try:
        if mode == "backup":
            print(f"Saved and checked: {backup.daily(folder, now_ms())}")
            return
        if already_running(url):
            raise backup.BackupError("MarketMind is running. Close it first.")
        rows = backup.listed(folder)
        if file is None and not rows:
            raise backup.BackupError("There is no backup yet.")
        chosen = file or backup.folder_of(folder) / rows[0]["name"]
        body = chosen.read_bytes()
        password = getpass.getpass("Password of this backup: ") if body.startswith(backup.MAGIC) else ""
        backup.lay_ready_bytes(folder, body, password)
        print(f"{backup.put_back(folder)}\nUsed: {chosen}")
    except (backup.BackupError, OSError, sqlite3.Error) as error:
        print(f"Nothing was changed. {error}")
        raise SystemExit(1) from None


def main() -> None:
    parser = argparse.ArgumentParser(prog="marketmind", description="Market research and paper trading on your computer.")
    parser.add_argument("mode", nargs="?", choices=["app", "mcp", "backup", "restore"], default="app")
    parser.add_argument("file", nargs="?", type=Path, help="for restore: the copy to put back (the newest one without it)")
    parser.add_argument("--port", type=int, default=int(os.environ.get("MARKETMIND_PORT", "8750")))
    parser.add_argument("--data", type=Path, default=None, help="where your records are kept")
    parser.add_argument("--offline", action="store_true", help="practice data only, no internet")
    parser.add_argument("--no-window", action="store_true", help="do not open a window")
    args = parser.parse_args()

    if args.mode == "mcp":
        from marketmind.api.mcp_server import main as run_mcp

        run_mcp()
        return

    if args.mode in ("backup", "restore"):
        copies(args.mode, args.data or data_folder(), args.file, f"http://127.0.0.1:{args.port}")
        return

    import uvicorn

    # Research runs beside the live prices. Taking turns more often keeps the screen quick while it works.
    sys.setswitchinterval(0.0005)

    from marketmind.api.server import create_app
    from marketmind.core.logs import setup_logging
    from marketmind.engine.app import Engine

    url = f"http://127.0.0.1:{args.port}"
    if already_running(url):
        print("MarketMind is already running. Opening its window.")
        if not args.no_window:
            open_window(url)
        return
    with socket.socket() as probe:
        if probe.connect_ex(("127.0.0.1", args.port)) == 0:
            print(f"Another program is already using port {args.port}. Close it, or start with: --port {args.port + 1}")
            raise SystemExit(1)
    folder = args.data or data_folder()
    setup_logging(folder / "logs")
    app = create_app(Engine(folder, online=not args.offline))
    print(f"MarketMind is starting at {url}\nYour records: {folder}\nKeep this window open. Press Ctrl+C to stop.")
    if not args.no_window:
        threading.Thread(target=_open_when_ready, args=(url,), daemon=True).start()
    uvicorn.run(app, host="127.0.0.1", port=args.port, log_level="warning", timeout_graceful_shutdown=3)


if __name__ == "__main__":
    main()
