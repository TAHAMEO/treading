"""The built screens are kept in the repo so Windows needs no Node. This fails if they are older than their source."""

import hashlib
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
WEB = ROOT / "ui" / "web"
STAMP = ROOT / "marketmind" / "web" / "source.txt"


def fingerprint() -> str:
    h = hashlib.sha256()
    keep = [p for p in (WEB / "src").rglob("*") if p.is_file() and ".test." not in p.name]
    for p in sorted([*keep, WEB / "index.html", WEB / "vite.config.ts", WEB / "package-lock.json"]):
        h.update(p.relative_to(WEB).as_posix().encode() + p.read_bytes().replace(b"\r\n", b"\n"))
    return h.hexdigest()


if sys.argv[1:] == ["--write"]:
    STAMP.write_text(fingerprint() + "\n", encoding="utf-8")
elif not STAMP.exists() or STAMP.read_text(encoding="utf-8").strip() != fingerprint():
    sys.exit("The built screens are out of date. Run: cd ui/web && npm run build")
