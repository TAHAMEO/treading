# MarketMind

Gold market research and paper trading on your own computer. Free, local, and unable to place a real order: that code does not exist here.

- **Windows:** download `MarketMind.bat` and double-click it. It installs what it needs for your user only, then opens.
- **Linux or macOS:** `uv run marketmind`
- **Guide (Hindi):** [docs/USER_GUIDE.md](docs/USER_GUIDE.md)
- **Claude:** say "connect" in Claude Desktop once it is set up under Connections; it opens the app if it is closed, and can only read
- **Exness, MetaTrader 5 and Binance:** reads prices and your account with read-only access, under Connections
- **Test report:** [docs/REPORT_EN.md](docs/REPORT_EN.md) (the first report, in Hindi, is [docs/REPORT.md](docs/REPORT.md))

## For developers

```
uv sync
cd ui/web && npm ci && npm run build && cd ../..
scripts/check.sh          # every check, one table
scripts/check.sh --quick  # without the browser tests
python scripts/build_single_file.py   # rebuilds MarketMind.bat
```

The plan is in [docs/plan/PLAN.md](docs/plan/PLAN.md), bugs found on the way in [docs/quality/bug_ledger.md](docs/quality/bug_ledger.md), and licences in [LICENSES.md](LICENSES.md).

This is not financial advice.
