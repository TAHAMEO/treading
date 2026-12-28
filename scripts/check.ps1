# Every check, one command. Needs uv and Node (run "npm ci" in ui/web once).
Set-Location (Join-Path $PSScriptRoot "..")
uv run python scripts/check.py @args
exit $LASTEXITCODE
