"""Builds MarketMind.bat: one file that installs and starts everything on Windows."""

import base64
import hashlib
import io
import re
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
UV_VERSION = "0.14.0"
UV_SHA256 = "4599E5FCAB7F4EB1C1524C2EAD0A95F825971B5D32015CDC22477193B4B7E27F"  # pragma: allowlist secret (a public checksum)

HEAD = r"""@echo off
setlocal
title MarketMind
echo.
echo   MarketMind
echo.
set "MM_BAT=%~f0"
powershell -NoProfile -ExecutionPolicy Bypass -Command "$t=[IO.File]::ReadAllText($env:MM_BAT); $a='::SCRIPT-'+'START'; $b='::SCRIPT-'+'END'; $i=$t.IndexOf($a)+$a.Length; & ([scriptblock]::Create($t.Substring($i, $t.IndexOf($b)-$i)))"
if errorlevel 1 goto failed
"%LOCALAPPDATA%\MarketMind\app\.venv\Scripts\marketmind.exe" %*
if errorlevel 1 goto failed
exit /b 0
:failed
echo.
echo   MarketMind did not start. The lines above say why.
if not defined MM_NO_PAUSE pause
exit /b 1
"""


def payload() -> bytes:
    files = [ROOT / n for n in ("pyproject.toml", "uv.lock", ".python-version", "LICENSES.md", "docs/USER_GUIDE.md")]
    files += [p for p in (ROOT / "marketmind").rglob("*") if p.is_file() and "__pycache__" not in p.parts]
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        for p in sorted(files):
            # A fixed date, so the same source always gives the same file.
            info = zipfile.ZipInfo(p.relative_to(ROOT).as_posix(), (2026, 1, 1, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            z.writestr(info, p.read_bytes())
    return out.getvalue()


def build() -> bytes:
    data = payload()
    digest = hashlib.sha256(data).hexdigest().upper()
    version = re.search(r'^version = "(.+)"', (ROOT / "pyproject.toml").read_text(encoding="utf-8"), re.M)
    values = {
        "VERSION": f"{version[1] if version else ''} {digest[:12]}",
        "UV_VERSION": UV_VERSION,
        "UV_SHA256": UV_SHA256,
        "PAYLOAD_SHA256": digest,
    }
    script = (ROOT / "scripts" / "launcher.ps1").read_text(encoding="utf-8")
    for name, value in values.items():
        script = script.replace(f"@{name}@", value)
    text = base64.b64encode(data).decode()
    lines = "\n".join(text[i : i + 120] for i in range(0, len(text), 120))
    whole = f"{HEAD}::SCRIPT-START\n{script}\n::SCRIPT-END\n::PAYLOAD-START\n{lines}\n"
    return whole.replace("\r\n", "\n").replace("\n", "\r\n").encode("ascii")


if __name__ == "__main__":
    target = ROOT / "MarketMind.bat"
    fresh = build()
    if sys.argv[1:] == ["--check"]:
        sys.exit(
            0
            if target.exists() and target.read_bytes() == fresh
            else "MarketMind.bat is out of date. Run: python scripts/build_single_file.py"
        )
    target.write_bytes(fresh)
    print(f"{target.name}: {len(fresh) / 1e6:.1f} MB")
