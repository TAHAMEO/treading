"""Connects the owner's own Claude Desktop app to MarketMind. No paid API is used."""

from __future__ import annotations

import json
import os
import shutil
import sys
from pathlib import Path
from typing import Any

from marketmind.core.clock import now_ms

NAME = "marketmind"


def server_entry() -> dict[str, Any]:
    return {"command": sys.executable, "args": ["-m", "marketmind", "mcp"]}


def config_files() -> list[Path]:
    """Where Claude Desktop keeps its settings, including the Microsoft Store version."""
    home = Path.home()
    if sys.platform == "win32":
        store_apps = Path(os.environ.get("LOCALAPPDATA", home / "AppData/Local")) / "Packages"
        folders = [
            Path(os.environ.get("APPDATA", home / "AppData/Roaming")) / "Claude",
            *store_apps.glob("Claude_*/LocalCache/Roaming/Claude"),
        ]
    elif sys.platform == "darwin":
        folders = [home / "Library/Application Support/Claude"]
    else:
        folders = [home / ".config/Claude"]
    return [f / "claude_desktop_config.json" for f in folders if f.is_dir()]


def _read(path: Path) -> dict[str, Any] | None:
    if not path.exists():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig") or "{}")
    except (ValueError, OSError):
        return None
    return data if isinstance(data, dict) and isinstance(data.get("mcpServers", {}), dict) else None


def status() -> dict[str, Any]:
    files = config_files()
    linked = [p for p in files if ((_read(p) or {}).get("mcpServers") or {}).get(NAME) == server_entry()]
    snippet = json.dumps({"mcpServers": {NAME: server_entry()}}, indent=2)
    return {
        "found": bool(files),
        "connected": bool(files) and len(linked) == len(files),
        "snippet": snippet,
        "claude_code": f'claude mcp add {NAME} -- "{sys.executable}" -m marketmind mcp',
    }


def connect() -> dict[str, Any]:
    """Adds one entry to Claude Desktop's settings, keeping everything else and a backup copy."""
    files = config_files()
    if not files:
        return {
            "ok": False,
            "error": "Claude Desktop was not found on this computer. Install it, open it once, then try again.",
        }
    for path in files:
        data = _read(path)
        if data is None:
            return {"ok": False, "error": "Claude Desktop's settings file could not be read, so it was left alone."}
        if path.exists():
            shutil.copy2(path, path.with_name(f"{path.name}.backup-{now_ms()}"))
        data.setdefault("mcpServers", {})[NAME] = server_entry()
        part = path.with_name(path.name + ".new")
        part.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
        part.replace(path)
    return {"ok": True}
