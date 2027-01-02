"""Fails if a file that git would publish looks like it holds a password, a key or the owner's private files."""

import json
import subprocess
import sys
from pathlib import Path

MADE = (".lock", "package-lock.json", ".png", ".bat")
ALLOWED = "pragma: allowlist secret"

listed = subprocess.run(["git", "ls-files", "-co", "--exclude-standard"], capture_output=True, text=True, check=True)
# Built screens, lock files and fonts are machine-made and full of long random-looking text.
files = [f for f in listed.stdout.split("\n") if f and not f.startswith("marketmind/web/") and not f.endswith(MADE)]
# The word book is a list of sentences. One of them is the label of a password box.
files = [f for f in files if f != "ui/web/src/words/book.ts"]
found = [f for f in files if f.startswith("private/") or "OWNER_" in f]
scan = subprocess.run([sys.executable, "-m", "detect_secrets", "scan", *files], capture_output=True, text=True, check=True)
for name, hits in json.loads(scan.stdout)["results"].items():
    lines = Path(name).read_text(encoding="utf-8").split("\n")
    # Marked lines are made-up values inside tests.
    found += [f"{name}:{h['line_number']} {h['type']}" for h in hits if ALLOWED not in lines[h["line_number"] - 1]]
print("\n".join(found))
sys.exit(bool(found))
