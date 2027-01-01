"""What this computer has: processor, memory, disk, graphics card and clock. Read once when asked, sent nowhere."""

from __future__ import annotations

import ctypes
import os
import platform
import shutil
import subprocess  # nosec B404
import sys
import time
from pathlib import Path
from typing import Any


class _Memory(ctypes.Structure):
    _fields_ = [
        ("length", ctypes.c_ulong), ("load", ctypes.c_ulong), ("total", ctypes.c_ulonglong), ("free", ctypes.c_ulonglong),
        ("total_page", ctypes.c_ulonglong), ("free_page", ctypes.c_ulonglong), ("total_virtual", ctypes.c_ulonglong),
        ("free_virtual", ctypes.c_ulonglong), ("free_extended", ctypes.c_ulonglong),
    ]  # fmt: skip


def memory() -> tuple[float, float] | None:
    """All and free memory in GB, or nothing when the system does not say."""
    if sys.platform == "win32":
        m = _Memory()
        m.length = ctypes.sizeof(m)
        if not ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m)):
            return None
        return m.total / 2**30, m.free / 2**30
    try:
        rows = dict(x.split(":", 1) for x in Path("/proc/meminfo").read_text(encoding="ascii").splitlines())
        return tuple(int(rows[k].split()[0]) / 2**20 for k in ("MemTotal", "MemAvailable"))  # type: ignore[return-value]
    except (OSError, KeyError, ValueError):
        return None


def graphics() -> str:
    """The name and memory of an NVIDIA card, if its own tool is there. Nothing in this app needs one."""
    tool = shutil.which("nvidia-smi")
    if tool is None:
        return ""
    try:
        done = subprocess.run(  # noqa: S603  # nosec B603
            [tool, "--query-gpu=name,memory.total", "--format=csv,noheader"],
            capture_output=True, text=True, timeout=5, check=True,
        )  # fmt: skip
    except (OSError, subprocess.SubprocessError):
        return ""
    return done.stdout.strip().splitlines()[0][:100] if done.stdout.strip() else ""


def look(folder: Path) -> dict[str, Any]:
    ram = memory()
    return {
        "system": platform.platform(), "processors": os.cpu_count(), "ram_gb": ram[0] if ram else None,
        "ram_free_gb": ram[1] if ram else None, "disk_free_gb": shutil.disk_usage(folder).free / 2**30,
        "graphics": graphics(), "zone": time.strftime("%Z"), "utc_offset_min": time.localtime().tm_gmtoff // 60,
    }  # fmt: skip
