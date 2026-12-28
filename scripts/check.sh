#!/bin/sh
# Every check, one command. Needs uv and Node (run "npm ci" in ui/web once).
cd "$(dirname "$0")/.." && exec uv run python scripts/check.py "$@"
