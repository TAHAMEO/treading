# MarketMind 1.1: test report

29 December 2026. Everything below was measured on the running app with live market data unless it says otherwise.

## 1. The short version

- **The app works.** Every action, every screen and every data source was tried. Prices, candles, volumes and indicators match the exchange or a second calculation.
- **The trading ideas do not work yet.** None of the 24 tests passed. The one that looked good, squeeze breakout on 1-hour gold, was tested again on older gold data it had never seen, and **it lost: −0.11 R per trade over 309 trades**. Do not trade it with real money.
- **Testing found 5 new faults. All 5 are fixed**, and each has a test so it cannot come back unnoticed.
- **Three things are clearly better than in 1.0:** the daily range estimate, the research judge, and order-flow volumes.
- **One part is still untested:** MetaTrader 5 with a real account. I had no account to test with.

## 2. How well does each part work?

| Part | Result | Rating |
|---|---|---|
| Prices and candles | 5,382 candles compared with the exchange: 0 different, 0 missing | Very good |
| Speed of prices | Usually 0.11 to 0.17 seconds old | Very good |
| Order book | Best price and all top 10 levels match, apart from split-second timing | Very good |
| Order-flow volumes | Identical to the exchange, after a fix | Very good |
| Indicators | 165,000 candles compared with TA-Lib, a widely used library: no meaningful difference | Very good |
| Safety checks and paper trading | 42 of 42 actions behaved correctly, including every refusal | Very good |
| Records | Killed 6 times while writing: 0 of 2,851 entries lost or doubled | Very good |
| Daily range estimate | 13% to 18% more accurate than a simple guess at the start of the day, and better as the day goes on | Good |
| Research judge | Passed none of 300 worthless ideas; can miss modest but real ones | Good, and strict |
| Claude connection | All 9 tools answered on the running app; it can only read | Good |
| Screens | 60 frames a second, slowest click 0.09 seconds | Very good |
| **Squeeze breakout** | Not proven on any market; failed on older gold data | **Not usable for real money** |
| **Sweep and return** | Not proven on any market; loses on Bitcoin and Ether | **Not usable for real money** |
| MetaTrader 5 connection | Tested only against a stand-in | Unknown |

## 3. The trading ideas

R is the amount risked on one trade. +0.10 R means earning a tenth of the risk on average. All results are after costs, on data hidden from the idea while its settings were chosen.

| Idea | Gold, broker costs | Gold, OKX costs | Bitcoin | Ether |
|---|---|---|---|---|
| Squeeze breakout, 15m | −0.01 (531) | +0.01 (56) | −0.20 (696) | −0.18 (826) |
| Squeeze breakout, 1h | +0.34 (84) | +0.47 (43) | −0.01 (207) | −0.05 (277) |
| Squeeze breakout, 4h | +0.34 (39) | +0.19 (38) | −0.19 (77) | −0.17 (88) |
| Sweep and return, 15m | +0.03 (656) | +0.02 (68) | −0.24 (350) | −0.26 (887) |
| Sweep and return, 1h | −0.04 (219) | −0.30 (76) | −0.32 (312) | −0.13 (365) |
| Sweep and return, 4h | +0.07 (48) | +0.06 (47) | −0.18 (89) | −0.19 (102) |

The number of trades is in brackets. Data: 60,413 gold candles from April 2025, and 105,121 each for Bitcoin and Ether over three years. None missing or broken.

### Was the good gold result real?

+0.34 R looked attractive, but 84 trades cannot settle it. So I wrote down a plan first, then ran the same test on gold prices from **before** the OKX contract existed (PAXG, a token backed by gold, September 2020 to April 2025).

| Idea on older gold data | Trades | Average | Likely range |
|---|---|---|---|
| **Squeeze breakout, 1h** | **309** | **−0.11 R** | **−0.23 to 0.00** |
| Squeeze breakout, 4h | 79 | −0.06 R | −0.33 to +0.21 |
| Sweep and return, 1h | 589 | −0.05 R | −0.15 to +0.05 |
| Sweep and return, 4h | 139 | +0.11 R | −0.12 to +0.32 |

The good result did not repeat, so it was probably luck. The app had marked it as not proven all along. The best use of the app today is learning, watching the market, checking your own ideas and paper trading.

## 4. What I improved

| What | Before | Now |
|---|---|---|
| Daily range estimate | One guess, fixed for the whole day | Updated every 15 minutes with how far price has already moved |
| Its typical error on gold, 16 hours into the day | 0.52 | **0.34, about 35% lower** (also 35% on Bitcoin and 36% on Ether) |
| Home screen | Typical and wide range only | Also a bar showing how much of a typical day is used up |
| Research judge: strong ideas it recognises | 10 of 30 | **25 of 30** |
| Research judge: worthless ideas it lets through | 1 of 300 | **0 of 300** |
| Running all 24 tests | One at a time, by hand | One button, about 25 seconds |
| Comparing tests | Open each one | One table for every idea and market |
| Research page download | 562 KB every two seconds | 8 KB |
| Longest pause of the live screen while research runs | 0.92 seconds | 0.17 seconds |
| Lost internet | Old prices still marked live for 15 seconds | Marked at once, and new paper trades refused at once |

The range error is measured on a logarithmic scale; lower is better. The recipe was chosen on Bitcoin and Ether, then confirmed on gold. The judge was measured on made-up markets where the right answer is known; the strong ideas earned about 0.64 R per trade. After many earlier tries the judge becomes stricter on purpose: with 408 earlier tries it recognised 13 of the same 30.

![Research](images/research-dark.png)
![Home](images/home-dark.png)

## 5. Quality

### Faults found in this round

| No. | How serious | What was wrong |
|---|---|---|
| 17 | Medium | 4 to 17 trades were lost each time the app connected, so that minute's volume was up to 2.5% too low |
| 18 | Medium | Prices were still marked live for 15 seconds after the internet was lost |
| 19 | Medium | The judge marked strong ideas down when weak ones were tested beside them |
| 20 | Small | Repeating a test on newer data counted as a new try, so the bar would have crept up for no reason |
| 16 | Small | Screen readers could not match the range numbers on Home to their names |

That makes 20 faults since the start, all fixed. The full list is in [bug_ledger.md](quality/bug_ledger.md). No fault of medium or higher severity is known to be open. That does not mean there are none.

### The full check, run repeatedly

One command runs 18 checks: code tests, types, security, leaked passwords, and every screen in a real browser in dark and light at three widths. The tests run in a different order each time.

| Time (UTC) | Order seed | Checks passed | Code tests | Browser tests |
|---|---|---|---|---|
| 18:09 | 611 | 18 of 18 | 380 | 26 |
| 18:10 | 622 | 18 of 18 | 380 | 26 |
| 18:11 | 633 | 18 of 18 | 380 | 26 |
| 18:12 | 644 | 18 of 18 | 380 | 26 |
| 18:13 | 655 | 18 of 18 | 380 | 26 |

A run just before these failed one browser test. The new test measured colours while the screen was still fading in, so the test was wrong, not the app. After the correction it passed 30 times out of 30, and the count above was started again from zero.

There are also 24 screen unit tests. The tests run through 94% of the Python code. Version 1.0 had 319 code tests.

### Do the tests really catch mistakes?

A program made small deliberate mistakes in the code, one at a time, to see whether the tests notice.

| Part | Mistakes made | Noticed |
|---|---|---|
| Position size and safety checks | 498 | 98% |
| Records | 467 | 94% |
| Order book | 142 | 93% |
| Paper trades | 376 | 93% |
| Research and range estimate | 1,017 | 92% |
| Indicators, chart marks and volumes | 1,010 | 93% |
| Trading ideas | 277 | 86% |

The first four rows are from version 1.0; that code has not changed since. The last three are new. When I first measured them, only about two thirds were noticed, so I added 47 tests with answers worked out by hand or in a second way. Those new tests found no wrong numbers in the app.

### Other measurements

| Test | Result |
|---|---|
| Every button, link and field pressed | 264 presses across the screens: all did something, no errors |
| Internet cut for 20 seconds while running | Trades refused during the cut; live again 11 seconds after it came back; volumes exact afterwards |
| Large-trader report | Latest week identical to the US regulator's own figures |
| Funding rate and next funding time | Identical to the exchange |
| Cost of opening and closing at once | 11.43 USD in fees, spread and slippage on the test trade, so paper trading is not flattering |
| Running without a stop | 48 minutes on live data: no crash, memory steady at about 205 MB. The exchange dropped the connection three times by itself; the app rejoined each time and no volume was lost |
| Clean Windows computer (GitHub) | First start 34 seconds, second start 5 seconds. Shortcut and Claude connection work |

## 6. What could still be wrong, and how likely

| Concern | Likelihood | What to do |
|---|---|---|
| **The MetaTrader 5 connection fails or shows a wrong price.** It has never met a real account | Medium | On first use, compare the price with your own MT5 |
| Windows warns about an unknown publisher, or antivirus blocks the file | High | The file has no paid certificate. Choose More info, then Run anyway |
| OKX is blocked by your internet provider or country | Low to medium | The app says "Not connected". The practice market still works |
| Real trading does worse than paper trading | High | Large orders and fast news get worse prices than the app assumes |
| Your broker's spread differs from the 0.35 USD assumed | Medium | Gold results with broker costs would shift |
| A stop hit in the same minute the trade was opened, just before you close the app, is missed | Low | Check open trades when you start the app again |
| Trouble after days without a restart | Low to medium | The longest measured live run was 48 minutes. If the app feels slow, restart it; nothing is lost |
| OKX changes its data format | Low, but one day | The app stops showing data rather than showing wrong data |
| A fault nobody has seen | There is always some chance | Settings, Health, Help file collects what is needed to find it |

**Not checked:** the original master prompt, its `specs` folder and the owner's decision list were never among the files I received, so I could not compare the app with them line by line.

## 7. Your two open decisions

Both are switched off and can be turned on in Settings.

1. **D22:** paper trading on Bitcoin and Ether. Research shows both ideas losing there, so I suggest leaving it off.
2. **D23:** saving order-book data to disk. Turn it on only if you want to study it later; it uses disk space.

## 8. How to run it

Double-click `MarketMind.bat`. It installs what it needs and opens the app. If you have version 1.0, use the new file in the same way; your records stay. Everything is free, with no account or key. The app cannot place a real order: that code does not exist in it.

Sources: [OKX public data](https://www.okx.com/docs-v5/en/), [CFTC weekly report](https://www.cftc.gov/MarketReports/CommitmentsofTraders/index.htm), [Binance public files](https://data.binance.vision/) (one-off check only). Research notes are in [RESEARCH.md](plan/RESEARCH.md).
