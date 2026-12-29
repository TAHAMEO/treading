# Research notes

Checked on 28 December 2026. "Tested" means a real request was sent from the build machine and real data came back.
"Read" means it comes from a web page and was not tested.

## 1. The finding that changes the design

The V1.2 report says real order flow is not available for gold for free. That is still true for a broker's XAUUSD CFD.
But OKX lists a **gold perpetual contract, `XAU-USDT-SWAP`**, and its public data needs no account, key or payment.

| Data | Result for `XAU-USDT-SWAP` | How it was checked |
|---|---|---|
| Order book, 400 levels a side, live updates | available, with `seqId` / `prevSeqId` for gap checks | tested |
| Trades with the aggressor side | available | tested |
| Open interest | about 33,395 oz (about $120M) at the time | tested |
| Funding rate | available, every 8 hours | tested |
| Liquidations | available | tested |
| 15-minute candles | available back to at least 27 April 2025 | tested |

What it is **not**: it is not the broker's XAUUSD price, and it is not COMEX gold futures. It is a crypto-exchange contract that
follows the gold price. OKX's help pages say that at weekends, when the spot gold market is closed, its index leans on other
crypto sources (read), so weekend moves deserve less trust. The app keeps it as a separate instrument and says this on screen.

## 2. Data sources

| Source | Used for | Cost | Status |
|---|---|---|---|
| OKX public REST and websocket (port 443) | gold, BTC and ETH perpetuals | free, no key | tested. Port 8443 was refused from the build machine |
| CFTC public reporting, dataset `72hh-3qpy`, code `088691` | weekly large-trader positions in COMEX gold | free | tested: report dated 21 Dec 2026 |
| MetaTrader 5 Python package 5.0.6231 | the owner's broker XAUUSD feed | free | Windows only, so **not testable here** |
| Binance spot | considered | free | tested, works; not used, because one venue per instrument keeps the source clear |
| Binance futures, Bybit | considered | free | both refused the build machine (HTTP 451 and 403) |

Lessons built into the design:
- OKX stopped filling the order-book `checksum` in June 2026 (read; the live message showed `checksum: 0`). Continuity must use `prevSeqId`.
- Binance's old futures address still accepted connections after it was retired but sent nothing (read, several bug reports).
  So health is judged by **age of the last data**, never by "the socket is open".
- MT5 `last` and `volume` are zero for CFDs because there is no exchange (read, MQL5 forum). Only tick counts exist.

## 3. Open-source parts

| Part | Choice | Licence |
|---|---|---|
| API | FastAPI, uvicorn, pydantic | MIT, BSD, MIT |
| Network | httpx, websockets | BSD |
| Numbers | numpy | BSD |
| Recorded data | pyarrow (Parquet) | Apache 2.0 |
| Password storage | keyring (Windows Credential Manager) | MIT |
| Main chart | TradingView Lightweight Charts 5 | Apache 2.0, attribution required, shown in the app |
| Motion | Motion for React | MIT |
| Command palette | cmdk | MIT |
| Icons, fonts | Lucide; Inter and JetBrains Mono | ISC; OFL |

Built in-house: order-book sync, footprint, heatmap, ladder, structure rules, evidence, sizing, gate, ledger, fill simulator,
research tests. Flowsurface (a Rust desktop app) covers order-flow charts, but it is a separate program, not a library to embed,
and its licence was not confirmed. No code was copied from it.

## 4. What published evidence says

- Over short intervals, price moves follow order-flow imbalance at the best bid and ask, more strongly when the book is thin
  ([Cont, Kukanov, Stoikov](https://arxiv.org/abs/1011.6402)). This describes the same moment; it is not proof of a forecast.
- Trying many rules and keeping the best one makes luck look like skill. The
  [deflated Sharpe ratio](https://papers.ssrn.com/abstract=2460551) corrects for the number of tries, so the app counts every try.
- One paper reports profitable intraday moving-average rules on gold
  ([gold and silver study](https://c.mql5.com/forextsd/forum/174/does_technical_analysis_beat_the_market__evidence_from_high_frequency_trading_in_gold_and_silver.pdf)),
  while a [study of Chinese index futures](https://arxiv.org/pdf/1710.07470) found costs removed the profit. Read as summaries only. Costs must be in every test.
- UK regulator experiments found that points, prize draws and similar features raise trading frequency and risk-taking
  ([FCA](https://www.fca.org.uk/publications/research-notes/research-note-digital-engagement-practices-trading-apps-experiment)).
  This supports the "no celebration" rule in the motion prompt.

## 4a. Our own check of the best-looking idea (29 December 2026)

Squeeze breakout on 1-hour gold candles looked good on the OKX contract (+0.34 R over 84 trades), but 84 trades are too few.
So it was tested again on gold prices from before that contract existed. The plan was written down before any result was seen.

- Data: PAXGUSDT, a token backed by gold, from the [Binance public files](https://data.binance.vision/): 40,325 one-hour candles,
  1 September 2020 to 8 April 2025, 19 missing, none impossible. A one-off check; the data is not part of the app.
- Method: the app's own study, unchanged. Unseen period from 5 July 2022.

| Idea | Trades | Average | Likely range | Verdict |
|---|---|---|---|---|
| Squeeze breakout, 1h (the main test) | 309 | -0.11 R | -0.23 to 0.00 | Not proven, and negative |
| Squeeze breakout, 4h | 79 | -0.06 R | -0.33 to +0.21 | Too few trades |
| Sweep and return, 1h | 589 | -0.05 R | -0.15 to +0.05 | Not proven |
| Sweep and return, 4h | 139 | +0.11 R | -0.12 to +0.32 | Not proven |

The good result did not repeat. The token is not the broker's XAUUSD, but a real edge in gold should have shown here too.

## 4b. Newest work (2025 and 2026, read as abstracts and summaries only)

| Finding | Source | What the app does with it |
|---|---|---|
| General forecasting AI models show small or no gain over "no change" on returns | [index futures, preregistered](https://arxiv.org/pdf/2611.12141), [five US stocks](https://arxiv.org/pdf/2606.27100) | No AI price prediction |
| Volatility can be forecast far better than direction; HAR models are the standard yardstick | [ML against HAR](https://arxiv.org/html/2601.13014), [learned measures](https://arxiv.org/abs/2611.07287v1) | Expected-range forecast with its own scorecard |
| Order-flow imbalance predicts seconds ahead, but one BTC study (a personal project) puts the edge at 0.1 to 0.5 bp against about 10 bp of cost | [walk-forward study](https://github.com/bartox12/perp-forecasting-research), [review and framework](https://papers.ssrn.com/sol3/papers.cfm?abstract_id=6938742) | Order flow is context, not a trade trigger |
| Sizing by volatility often fails out of sample | [Cederburg and others](https://econpapers.repec.org/RePEc:eee:jfinec:v:138:y:2020:i:1:p:95-117) | Fixed risk per trade, no volatility-timing claim |
| MCP Python SDK 2 renamed `FastMCP` to `MCPServer` | [SDK notes](https://py.sdk.modelcontextprotocol.io/whats-new/) | Built on SDK 2 |

## 5. Sources for the data lessons

[OKX checksum notice (mirror)](https://okx-api.aperture.finance/id/help/okx-order-book-channels-checksum-field-deprecation) ·
[OKX commodity perpetuals](https://www.okx.com/pt/help/commodity-perpetuals) ·
[Binance endpoint split](https://github.com/jesse-ai/jesse/issues/562) ·
[MT5 zero volume](https://www.mql5.com/en/forum/482291) ·
[CFTC reports](https://www.cftc.gov/MarketReports/CommitmentsofTraders/index.htm) ·
[Lightweight Charts](https://tradingview.github.io/lightweight-charts/docs)
