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

## 4c. The long check: 13 markets, three ideas (29 December 2026)

The rules, dates and pass marks were written down before the results were seen. Rules were searched on Bitcoin, Ether and a gold
token in earlier years (14 rules, 22 looks). Two went on to later years and to ten more coins that were not used in the search.
The numbers below come from the app's own code: `python scripts/long_check.py <folder of price files>` writes
`marketmind/research/long_check.json`, which the app shows. All results are after costs. R is the amount risked on one trade.

| Idea | Trades | Won | Average | Likely range |
|---|---|---|---|---|
| **Trend follow, 4h** (20-day range, stop 3 ATR behind the best close, no target) | 2,179 | 36% | **+0.152 R** | +0.018 to +0.310 |
| Squeeze breakout, 1h | 8,690 | 31% | -0.058 R | -0.110 to -0.004 |
| Squeeze breakout, 4h | 2,811 | 33% | -0.018 R | -0.110 to +0.080 |
| Sweep and return, 1h | 12,324 | 28% | -0.104 R | -0.141 to -0.065 |
| Sweep and return, 4h | 3,349 | 29% | -0.061 R | -0.138 to +0.018 |

Trend follow by group: gold token +0.154 R over 84 trades (-0.130 to +0.492), Bitcoin and Ether +0.301 R over 216
(-0.025 to +0.713), ten other coins +0.135 R over 1,879 (-0.002 to +0.300). No group is proven alone; only all of them together are above zero.

Limits, which matter as much as the result:

- It lost 64% of its trades, with up to 16 losses in a row. About half of the profit came from the best 5% of trades.
- 2022 was a losing year. One year is far too short to judge the rule.
- Coins move together, so 2,179 trades hold much less evidence than the number suggests. The range groups trades by month for this reason.
- The ten coins were chosen by age on the exchange. Coins that disappeared are still under-represented.
- Costs for the ten coins are an estimate. A first run used a wrong fixed cost for cheap coins; that was corrected after its result was seen, without changing rules or dates.
- The gold token is not the broker's XAUUSD.

A high win rate is not the goal by itself: a pullback rule in the same search won 61% to 63% of its trades and still lost money.

## 5. Sources for the data lessons

[OKX checksum notice (mirror)](https://okx-api.aperture.finance/id/help/okx-order-book-channels-checksum-field-deprecation) ·
[OKX commodity perpetuals](https://www.okx.com/pt/help/commodity-perpetuals) ·
[Binance endpoint split](https://github.com/jesse-ai/jesse/issues/562) ·
[MT5 zero volume](https://www.mql5.com/en/forum/482291) ·
[CFTC reports](https://www.cftc.gov/MarketReports/CommitmentsofTraders/index.htm) ·
[Lightweight Charts](https://tradingview.github.io/lightweight-charts/docs)
