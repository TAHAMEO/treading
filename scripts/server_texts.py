"""Every sentence the engine can send to the screen, in the form the word book uses: {} stands for what is filled in."""

from __future__ import annotations

import ast
import re
import sys
from pathlib import Path

ROOT = Path(__file__).parent.parent / "marketmind"
LEFT_OUT = {
    "api/mcp_server.py", "api/claude_setup.py", "core/logs.py", "core/pdf.py", "__main__.py", "data/recorder.py",
    "engine/assistant.py", "data/local_ai.py", "data/demo.py", "news/feeds.py",
}  # fmt: skip
KEPT_OUT = re.compile(
    r"(SELECT|INSERT|UPDATE|DELETE|CREATE|PRAGMA|DROP|ALTER|BEGIN|COMMIT|ATTACH|Content-|Mozilla|application/|text/)"
)
FOR_LOGS = {"info", "debug", "warning", "error", "exception", "execute", "executescript", "compile"}


def _quiet(tree: ast.Module) -> set[int]:
    """Notes for programmers, checks, and names that only the program reads."""
    out: set[int] = set()
    for n in ast.walk(tree):
        if isinstance(n, ast.Expr) and isinstance(n.value, ast.Constant):
            out.add(id(n.value))
        if isinstance(n, ast.Assert):
            out |= {id(x) for x in ast.walk(n)}
        if (
            isinstance(n, ast.Call)
            and isinstance(n.func, ast.Attribute)
            and n.func.attr in FOR_LOGS
        ):
            out |= {id(x) for x in ast.walk(n)}
    return out


def texts() -> dict[str, str]:
    found: dict[str, str] = {}
    for path in sorted(ROOT.rglob("*.py")):
        name = path.relative_to(ROOT).as_posix()
        if name in LEFT_OUT:
            continue
        tree = ast.parse(path.read_text(encoding="utf-8"))
        quiet, inside = _quiet(tree), set()
        for n in ast.walk(tree):
            if isinstance(n, ast.JoinedStr):
                inside |= {id(x) for x in ast.walk(n) if x is not n}
        for n in ast.walk(tree):
            if id(n) in quiet or id(n) in inside:
                continue
            if isinstance(n, ast.JoinedStr):
                s = "".join(str(v.value) if isinstance(v, ast.Constant) else "{}" for v in n.values)
            elif isinstance(n, ast.Constant) and isinstance(n.value, str):
                s = n.value
            else:
                continue
            s = s.strip()
            bare = s.replace("{}", "")
            if (
                re.match(r'^[A-Z{"]', s)
                and re.search(r"[a-z]{2}", bare)
                and (" " in bare.strip() or bare.istitle())
                and not KEPT_OUT.search(s)
                and "\n" not in s
            ):
                found.setdefault(s, name)
    return found


if __name__ == "__main__":
    known = set(Path(sys.argv[1]).read_text(encoding="utf-8").split("\n")) if len(sys.argv) > 1 else set()
    for text, where in texts().items():
        if text not in known:
            print(f"{where}|{text}")
