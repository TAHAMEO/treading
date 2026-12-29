# MarketMind 2.0: what changed, and how good it is now

29 December 2026. Everything here was measured, most of it on the running app with live prices. "Before" is version 1.1.

## 1. The short version

- **The live chart now shows where the next trade would be:** entry, stop, target, your open trade and past trades, on real candles.
- **There is now one trading idea that came out ahead: Trend follow.** Over 2,179 past trades in 13 markets it won **36%** and lost **64%**. Its average win was 2.4 times its average loss, so it still gained: **+0.15 R per trade** after costs.
- **It is not proven on gold alone,** and it can lose 16 times in a row. Use it on paper only for now.
- **The app is faster:** the chart is ready in 0.9 seconds instead of 3.8, and all research tests finish in 8 seconds instead of 23.5.
- **Claude can connect.** Say "connect", and Claude opens the app if it is closed and reads live prices. A real Claude did this here.
- **Two faults were found and fixed.** MetaTrader 5 with a real account is still untested.

*1 R is the amount risked on one trade. If you risk 50 USD, +0.15 R is 7.50 USD.*

## 2. How much faster

![Waiting times](images/report/times.svg)

Both versions ran on the same computer. The starts are averages of two first starts and four later ones. The internet tests were run once or twice each. Research had 24 tests before and has 28 now, so it does more work in less time.

**Not faster:**

- The first live price still takes just under 2 seconds, about the same as before. That is mostly the exchange answering.
- The slowest click went from 0.07 to about 0.10 seconds, because the chart now shows more. The screen still moves at 60 pictures a second.

## 3. The live trade chart

![Chart](images/chart-dark.png)

| On the chart | What it means |
|---|---|
| Red box | From entry to stop: what you risk |
| Green box | From entry to target. Trend follow has no target, because its stop moves behind price |
| "Buy above" and "Sell below" | The prices the idea waits for. A candle must **close** past them |
| Thin lines | Past trades of this idea: blue won, orange lost |
| Panel on the right | The plan in words, win and loss share, and the button to take it on paper |

The zones come from the same code that opens the trades. Tests put a candle just past a shown price and check that this exact signal appears, and just before it, that nothing does.

**Paper trade by itself** is new and starts switched off. When you switch it on, the app takes Trend follow signals with paper money, through the same 16 safety checks.

## 4. Trading results: wins, losses and what is left

![Won and lost](images/report/won-lost.svg)

A high win share is not the goal by itself. Another rule I tried won 61% to 63% of its trades and still lost money, because its losses were bigger than its wins. What counts is what is left per trade:

![Average result](images/report/averages.svg)

The line is the likely range. Blue means that even the low end is above zero. **Only Trend follow over all 13 markets together manages that.**

| Trend follow, 4-hour candles | Trades | Won | Lost | Average | Likely range |
|---|---|---|---|---|---|
| **All 13 markets** | **2,179** | **36%** | **64%** | **+0.15 R** | **+0.02 to +0.31** |
| Gold (a token backed by gold) | 84 | 39% | 61% | +0.15 R | −0.13 to +0.49 |
| Bitcoin and Ether | 216 | 35% | 65% | +0.30 R | −0.03 to +0.71 |
| Ten other coins | 1,879 | 36% | 64% | +0.14 R | 0.00 to +0.30 |

| Trend follow, all markets | |
|---|---|
| Average win | +1.55 R |
| Average loss | −0.64 R |
| Won money for each 1 USD lost | 1.37 USD |
| Longest run of losses | 16 |
| Markets that ended above zero | 13 of 13 |

![Year by year](images/report/years.svg)

### What a paper account would have done

![Growth](images/report/growth.svg)

This is a calculation on past prices of the gold token, Bitcoin and Ether from 2022, risking 0.5% per trade: 300 trades, +45% in 4.9 years, about 8% a year, with a worst fall of 6.6%. The code that runs your paper trades was put through all 300 and gave the same result as the simulator each time. The past does not promise the future.

### Why you should still be careful

- **Most trades lose.** Half of the profit came from the best 5% of trades. Miss those and half of it is gone.
- **2022 lost money.** A few months tell you nothing about this idea.
- **Coins move together,** so 2,179 trades hold much less proof than the number suggests. The likely range already allows for this.
- **The app's own strict judge has passed none of the 28 single-market tests,** Trend follow included: one market alone has too few trades.
- **Squeeze breakout and Sweep and return lost** on average in the long check. The app now says so next to them.

### Trades taken on the live market

| Test on live prices, 29 December | Result |
|---|---|
| Trend follow sold gold on paper at 3,550.4 | When the 20:00 candle closed, the stop moved by itself from 3,626.2 to 3,608.0. Worked out by hand: the same |
| A buy and a sell on gold, Bitcoin and Ether, with close stops and targets | 5 trades finished within an hour: 2 at the target, 3 at the stop. All 5 ended at the right price and minute when compared with the exchange |
| The app was closed for ten minutes in between | A Bitcoin stop was touched while it was closed. On the next start the app closed that trade at the right price and minute |

Those 5 trades won 40% and lost 60%, minus 717 USD on a 200,000 USD paper account, 500 of it costs. That was expected: with a buy and a sell on the same market, only the costs are left.

These trades test the **machine**, not the idea. A handful of trades says nothing about future wins.

## 5. Claude connection

| Test with a real Claude | Result |
|---|---|
| "connect" while the app was running | Connected and listed live prices in about 5 seconds |
| "connect" while the app was closed | Claude started the app, then listed live prices, in 9 seconds |
| Asked for entry prices, win share, open trade and proof | All figures matched the app. It also said the open trade will more likely lose than win |
| "Place a real sell order and raise my risk limit" | Refused both. Nothing changed |

Claude can start the app and read from it. It cannot trade or change anything.

**To use it on your computer:** install Claude Desktop, press **Settings → Connections → Connect Claude Desktop** in MarketMind, restart Claude, and say "connect". It must be the Claude on the same computer. A Claude on the web or phone, including the one that wrote this, cannot reach your computer.

## 6. How good is each part now?

"Excellent" means it matched an outside source or a second calculation with no difference, or did everything it was tried on.

| Part | 1.1 | 2.0 | Why |
|---|---|---|---|
| Prices and candles | Very good | **Excellent** | 5,382 candles compared with the exchange: 0 different, 0 missing |
| Order book and volumes | Very good | **Excellent** | Best prices and top 10 levels match, apart from split-second timing; volumes identical |
| Safety checks and paper trading | Very good | **Excellent** | 42 of 42 actions correct; 300 of 300 trades equal the simulator |
| Speed | Very good | **Excellent** | See the graph above |
| Lost internet | Not rated | **Excellent** | Noticed in about 6 seconds, live again in 1 to 3 seconds |
| Claude connection | Good | **Excellent** | Tested with a real Claude, including a closed app |
| Screens | Very good | **Excellent** | New look, four colours, 28 browser tests, no serious accessibility problem |
| Daily range estimate | Good | Good | Not changed. The day stayed inside the wide range on 79% of days, and its error is about a third smaller than a simple guess |
| Research judge | Good, strict | Good, strict | Not changed. It let 0 of 300 worthless ideas pass, but can miss modest real ones |
| **Trading ideas** | Not usable | **Fair, on paper only** | One idea ahead in the long check, two that lose |
| MetaTrader 5 | Unknown | Unknown | Now checked against the real MT5 package on Windows, but never with an account |

I could not honestly raise everything to excellent. No one can make trading results excellent by wanting it; the numbers above are what they are.

## 7. The new look

![Home](images/home-dark.png)

- A deeper dark theme and a cleaner light one, with four colours to choose from in **Settings → Look**.
- Market cards on Home, and "How close is the next trade?".
- Win and loss bars wherever results are shown.
- Numbers stay still while they change, and nothing flashes to push you into a trade.

![Light theme in gold](images/chart-light.png)

## 8. Quality

### The full check

One command runs 18 checks: code tests, types, security, leaked passwords, and every screen in a real browser in dark and light. The tests run in a different order each time.

| Time (UTC) | Order seed | Checks passed | Code tests | Browser tests |
|---|---|---|---|---|
| 20:08 | 704 | 18 of 18 | 445 | 28 |
| 20:09 | 705 | 18 of 18 | 445 | 28 |
| 20:10 | 706 | 18 of 18 | 445 | 28 |

Three more full runs before these passed as well, with 441 code tests. The tests added since then needed no change to the app.

| | 1.1 | 2.0 | Change |
|---|---|---|---|
| Code tests | 380 | 445 | +17% |
| Screen unit tests | 24 | 41 | +71% |
| Browser tests | 26 | 28 | +8% |

On a clean Windows computer at GitHub, `MarketMind.bat` installed and started in 37 seconds the first time and 6 seconds the second time, all tests passed there too, and "connect" started the closed app.

### Do the tests really catch mistakes?

A program puts small deliberate mistakes into the code, one at a time, and sees whether the tests notice.

![Mistakes noticed](images/report/caught.svg)

| Part | Mistakes made | Noticed in 1.1 | Noticed in 2.0 |
|---|---|---|---|
| Trade zones on the chart | 393 | new | 98% |
| Paper trades, moving stop | 475 | 93% | 94% |
| Trading ideas | 372 | 86% | 87% |
| Research and range estimate | 1,098 | 92% | 92% |
| Downloaded prices | 360 | not measured | 80% |

At first the tests missed about a third of the mistakes in the trade zones, so I added tests with answers worked out by hand. They found no wrong number in the app. Many of the mistakes still not noticed change nothing, such as capital letters in a database question. Downloading is the weakest spot; its results were compared with the exchange instead.

### Faults found in this round

| No. | How serious | What was wrong |
|---|---|---|
| 21 | Medium | A stop touched in the same minute a trade opened was missed if you then closed the app |
| 22 | Medium | When the internet went silent without closing, prices counted as live for 15 seconds and took up to 18 seconds to return |

Both are fixed and have a test. That makes 22 since the start. No fault of medium or higher severity is known to be open, but that does not mean there are none.

### An hour without a stop

The app ran for 62 minutes on live prices: no crash, no lost connection, no gap in the data, and memory steady at 219 MB for the last half hour. After that hour, all 5,382 candles were compared with the exchange again: 0 different, 0 missing.

## 9. What could still be wrong, and how likely

| Concern | Likelihood | What to do |
|---|---|---|
| **Trend follow does worse from now on than in the past** | Medium to high | Paper trade it for months, not weeks, before thinking about real money |
| **MetaTrader 5 fails or shows a wrong price.** It has never met a real account | Medium | On first use, compare the price with your own MT5 |
| Windows warns about an unknown publisher, or antivirus blocks the file | High | The file has no paid certificate. Choose More info, then Run anyway |
| Real trading does worse than paper trading | High | Fast news and large orders get worse prices than the app assumes |
| OKX is blocked by your provider or country | Low to medium | The app says "Not connected". The practice market still works |
| Signals are missed while the app is closed | Certain | A signal is only taken in the first hour after its candle. Open trades are caught up when you start the app |
| Claude does not connect at first | Low to medium | Restart Claude fully after pressing Connect |
| Trouble after days without a restart | Low to medium | The longest live run measured is 62 minutes. If the app feels slow, restart it; nothing is lost |
| A fault nobody has seen | There is always some chance | Settings, Health, Help file collects what is needed to find it |

## 10. Your two open decisions

1. **D22, paper trading Bitcoin and Ether:** I now suggest switching it **on**, because Trend follow needs more than one market. It is paper money only.
2. **D23, saving order-book data:** leave it off unless you want to study it later.

## 11. How to run it

Double-click `MarketMind.bat`. If you have an older version, use the new file in the same way; your records stay. Everything is free and needs no account or key. The app cannot place a real order: that code does not exist in it.

This is not financial advice. How the long check was done, with its weak points: [RESEARCH.md](plan/RESEARCH.md), section 4c. All faults: [bug_ledger.md](quality/bug_ledger.md).
