# MarketMind build plan

## 1. Goal

A desktop-style app that runs on the owner's PC, shows gold (and BTC/ETH) clearly, tests trading ideas honestly, and lets the
owner practise on paper. It never sends a real order. Everything in it is free.

## 2. What was given and what was missing

Received: the quality prompt, the motion prompt, the approval checklist and the V1.2 report (kept out of this public repo).
Not received: the final master build prompt, `specs/`, the UI mockup and `OWNER_DECISIONS.md`.

So rules R01–R23, the 17 components, the names of the 8 workspaces, the 21 evidence categories, datasets SD-01 to SD-25 and the
worked cases were **not available**. This build follows every rule that the four files state directly, and section 7 lists what
had to be decided here. When the master prompt turns up, compare it with section 7 first.

## 3. Rules that never bend

1. No code that can place, change or check a broker order. A scan fails the build if such a name appears.
2. MT5 is read-only. An account whose password can trade is refused.
3. One writer: every change goes through one command queue.
4. Fail closed: any error in the safety gate means BLOCKED.
5. Missing data is never neutral. It is shown as missing, with the reason.
6. A signal is only shown from the moment it was confirmed.
7. Paper, real-record and investing ledgers are separate, and nothing moves between them.
8. Nothing is called proven until it passes the test in section 6.
9. Numbers never animate, and nothing celebrates.

## 4. Structure

One Python program holds the engine and the local API. The browser window only displays and sends commands.

```
OKX / MT5 / CFTC / demo  ->  market state  ->  features  ->  evidence  ->  setups  ->  safety gate  ->  decision card
                                   |                                                       |
                                recorder                              command queue -> ledgers, paper trades, settings, audit
```

| Package | Job |
|---|---|
| `core` | types, clock, instruments, settings, logs |
| `data` | OKX, MT5 (read-only), CFTC, demo feed, history download, recorder |
| `book` | order-book sync with gap detection |
| `features` | volatility, structure, order flow |
| `evidence` | 21 categories in groups, one vote per group |
| `strategy` | the two trading ideas under test |
| `risk` | position size, safety gate |
| `ledger` | hash-chained records |
| `paper` | the one fill simulator, paper trades |
| `research` | backtest, walk-forward, baselines, deflated Sharpe |
| `engine`, `api` | command queue, run loop, local web server |

## 5. Screens

| # | Screen | Question it answers |
|---|---|---|
| W1 | Home | What is happening, and does anything need me? |
| W2 | Chart | Where is price, and what has it done? Includes replay |
| W3 | Order flow | Who is buying and selling, and where are the big orders? |
| W4 | Setups | Is there a setup, and why is it allowed or blocked? |
| W5 | Paper trading | How is practice going? |
| W6 | Research | Does this idea really work after costs? |
| W7 | Records | My real trades and investments, kept separately |
| W8 | Settings and health | Is everything working, and what are my limits? |

Made easy to use: a first-run guide, a Simple/Expert switch, a "?" explanation on every panel, plain-English reasons, search with
Ctrl+K, light and dark themes, a reduced-motion switch, and one double-click file to start on Windows with no Node install.

## 6. When an idea counts as proven

On unseen data, after costs, it must beat not trading, a simple breakout rule and the same idea without its filter; have at least
100 unseen trades; have the low end of its 95% range above zero; and have a deflated Sharpe probability of at least 95% given
every variation ever tried. The allowance for luck assumes worthless ideas differ only by chance (1 / sqrt(trades)); the paper's
version, which uses the spread seen between tries, marked strong ideas down when weak ones were tested beside them (bug 19). Otherwise it stays "not proven" and can only be used on paper.

## 7. Decisions made here because the master prompt was missing

| Topic | Choice |
|---|---|
| Gold order flow | Added as a separate instrument, Gold perpetual (OKX) |
| D22, BTC/ETH paper trading | **Not decided for the owner.** Viewing works; paper trading stays locked until switched on in Settings |
| D23, recording order-book data | **Off** until switched on in Settings |
| Gate order, evidence list, screen names | Defined here |
| News | No free calendar with clear terms was confirmed, so the owner adds events and confirms once a day; unconfirmed means BLOCKED |
| Storage | SQLite for records, Parquet for recorded market data |

## 7b. Added after the owner's later messages

- **Claude connection (MCP).** Claude Desktop or Claude Code can read the app: prices, evidence, setups, paper results, research.
  It is read-only: no tool can open a trade, change a limit or touch a ledger. It uses the owner's own Claude app, not a paid API.
- **Checked test data.** One click downloads real gold history, tests it for gaps, duplicates and impossible candles, and stores
  a fingerprint, so each research result names the exact data it used. The data is not stored in this repo, which is public.
- **One file.** `MarketMind.bat` installs and starts everything on Windows.
- **Extra features:** expected-range forecast (HAR, scored against a naive forecast), volume profile and VWAP, price alerts,
  trade journal, performance statistics, position-size calculator, market-session clock, CSV export.
- **Left out on purpose:** AI price prediction. 2026 studies found general forecasting models add little or nothing over
  "no change" on returns, so it would look clever and mislead.

## 7c. Version 2.0

- **Trade chart:** live candles with the prices the chosen idea waits for, its stop and target, the open paper trade and past trades.
- **Trend follow:** a third idea, with a stop that moves behind price. It is the only one that came out ahead in the long check.
- **Paper trade by itself:** off until switched on. Only ideas ahead in the long check, only paper money, through the same 16 checks.
- **Claude says connect:** the `connect` tool starts the app if it is closed. Every other tool only reads.
- **Faster and steadier:** candles kept between starts, research in parallel, a silent connection noticed after 5 seconds.

## 7d. Version 3.0

- **Smart breakout:** the breakout entry with a trained score, half closed early, stop to the entry, the rest follows price. Trend follow now uses the same score.
- **Nine timeframes:** 5m, 10m, 15m, 30m, 1h, 2h, 3h, 4h and 1D together in one table, and five of them inside the score.
- **Indicators:** 20 of them, each with its result over many years, its last signal, its lines and its trades on the live chart.
- **Risk:** two more safety checks (18 now): a stop after a fall from the best, and only one trade per market family in one direction.
- **Gold costs** can be OKX or a broker, and the app only trades by itself where the long check was ahead at those costs.
- **What could one year look like:** good and bad years drawn from the idea's real results.

## 8. Order of work

1. Core, features, book sync, with tests
2. Sizing, gate, ledger, fill simulator, paper trades, with tests
3. Data sources, then the engine and API
4. Research on real gold history
5. Design system, then the 8 screens
6. Check rounds until three clean runs in a row
7. Report, user guide, screenshots

## 9. Review log

**Review 1, against the four files.** Added: crash reports and the debug bundle; liquidation, open-interest and funding panels;
the component gallery; the "paper only" wording on ELIGIBLE, since an unproven idea must not look approved for real money.

**Review 2, how it could fail.** Changed: health uses data age, not socket state; money uses decimal numbers and travels as text;
a bar that touches both stop and target counts as a loss; entries fill at the next bar's open; local server checks the Host and
Origin headers so another website cannot send commands; the news check expires every day; weekend gold prices carry a warning.

**Review 3, can a non-programmer use it, and can it be finished.** Changed: demo data starts with no internet or account, and is
marked simulated everywhere; the finished UI is stored in the repo so Windows needs no Node; Binance was dropped, because one
well-tested exchange source is better than two; MT5 is built and tested against a stand-in, and stated as untested on the real one.
