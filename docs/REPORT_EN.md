# MarketMind 3.0: a higher win rate, and what every indicator is worth

29 December 2026. Everything here was measured on real prices. "Before" is version 2.0.

## 1. The short version

- **The win rate went from 36% to 65%.** The new idea, **Smart breakout**, won 65 of 100 trades in years it had never seen, and still made money after costs: **+0.08 R per trade** over 1,149 trades.
- **How:** the app learned from 378,569 old breakouts which ones tend to work. It gives each new one a score, skips the weak ones, and takes half the profit early.
- **The gain per trade is small.** A calculated middle year at 0.5% risk is about +7.5%, a bad one −2.9%, and about one year in eight loses money.
- **Gold alone is not proven.** At a broker's costs it was ahead, but only just. **At OKX fees it loses.**
- **All 20 indicators are now tested** on 9 timeframes, with 4.55 million trades, and shown on the live chart. On gold, none of them made clear money alone.
- **Keep it on paper money for now.** Section 9 says what could still go wrong.

*1 R is the amount risked on one trade. If you risk 50 USD, +0.08 R is 4 USD.*

## 2. Wins and losses

![Won and lost](images/report/won-lost.svg)

| | Trend follow in 2.0 | **Smart breakout, new** | Trend follow, new score |
|---|---|---|---|
| Won | 36% | **65%** | 36% |
| Lost | 64% | **35%** | 64% |
| Average win | +1.55 R | +0.56 R | +1.52 R |
| Average loss | −0.64 R | −0.84 R | −0.65 R |
| Average per trade | +0.15 R | +0.08 R | +0.12 R |
| Won money for each 1 USD lost | 1.37 USD | 1.26 USD | 1.29 USD |
| Longest run of losses, all markets together | 16 | **6** | 15 |
| Longest run in the worst group | Not measured | **8** (gold alone) | 16 (Bitcoin and Ether) |

The 2.0 column was measured on 13 coin markets, the new ones on real spot gold, Bitcoin and Ether, so they cannot be compared exactly. On real spot gold, which I did not have before, the old rule made nothing: −0.02 R over 190 trades.

**More wins do not mean more money.** Smart breakout wins far more often, but Trend follow kept a little more per trade. Smart breakout is easier to live with: shorter losing runs and smaller falls. Both are in the app, and you choose in Settings.

![Average result](images/report/averages.svg)

The line is the likely range. Blue: even the low end is above zero. Orange: even the high end is below. Grey: could be either.

- **The score helps.** Without it, the same trades won 60% and lost a little (−0.01 R).
- **Squeeze breakout and Sweep and return lose money.** I tried to repair both and could not. They stay for learning only, and the app does not trade them by itself.

![Year by year](images/report/years.svg)

Seven of eight years were above zero, but 2026 only just.

### What one year could look like

![One year](images/report/one-year.svg)

This draws 4,000 possible years from the idea's own results since 2022. In the app you can change the risk and see it again.

| Risk per trade | Middle year | Bad year (1 in 20) | Usual deepest fall |
|---|---|---|---|
| 0.5% | +7.5% | −2.9% | 4.4% |
| 1% | +15% | −6% | 8.6% |

These are calculations from the past, not a promise.

## 3. Why did so many trades lose?

| What I found | What was changed |
|---|---|
| **45% of losing trades had first been ahead** by half of the money at risk, then gave it back | Half is now closed at that point, and the stop moves to the entry |
| **Costs eat short candles.** On gold, costs are 30% of the usual stop on 5 minutes, 7% on 1 hour, 4% on 4 hours | Automatic trades use 1h, 2h, 3h and 4h only |
| **Breakouts against the bigger timeframes fail more** | Five timeframes are part of the score |
| Gold at OKX fees loses | You can choose a broker's costs, and the app refuses automatic gold trades at OKX fees |
| A high win rate can be bought with tiny targets: 75% wins, but no money left | Judged on money and wins together |

**A version with 70% wins exists.** I did not use it, because its profit was not proven (+0.02 R, likely from −0.02 to +0.06).

## 4. Every indicator, tested

The number is the share of trades won. All use the same simple exit, with stop and target equally far away, so 50% is a coin flip before costs.

**Gold, 2009 to 2026, broker costs**

![Gold](images/report/indicators-gold.svg)

**Bitcoin and Ether, 2018 to 2026, OKX fees**

![Bitcoin and Ether](images/report/indicators-crypto.svg)

| | Clearly ahead | Could be luck | Clearly lost | Too few trades |
|---|---|---|---|---|
| Gold, 180 combinations | **0** | 52 | 124 | 4 |
| Bitcoin and Ether, 180 combinations | **2** (Keltner break, 3h and 4h) | 51 | 123 | 4 |

- **5, 10 and 15 minutes lose with every indicator.** That is mostly costs.
- **Breakouts on 2 to 4 hours are the least bad,** which is why the new idea is built on them.
- With 180 tries, a few good-looking results are expected by luck. Two out of 180 is not proof.

**In the app:** click any cell on the new **Indicators** screen. It explains the indicator in plain words, says when it last said buy or sell, and shows its lines and past trades on the live chart.

![Indicators](images/indicators-dark.png)

## 5. All timeframes together

The top of the Indicators screen shows 5 and 10 minutes, 15 and 30 minutes, 1, 2, 3 and 4 hours and 1 day side by side: the trend, how many indicators say buy or sell, where price is in its range, and how much costs weigh. The arrows above the chart show the same trend for each timeframe.

## 6. The live chart

![Chart](images/chart-dark.png)

New since 2.0: the score with its reasons, the price where half is closed, any of the 20 indicators with its trades, and 10-minute, 2-hour and 3-hour candles.

## 7. Risk management

There are now 18 safety checks before a paper trade, two of them new:

- **Fall from the best:** new trades stop when the account is 10% below its highest point. You look at what went wrong and press "Start again".
- **One trade per market family:** Bitcoin and Ether usually move together, so the app will not buy both. In the replay this cut the deepest fall from 7.6% to 4.6%, and the yearly gain from about 7.6% to 5.7%.

At 2% risk per trade the deepest fall was 28%. **Stay at 0.5% or below.**

## 8. Tests

### New prices nobody had looked at

After everything was finished, I ran it once on fresh prices: gold from 14 November, Bitcoin and Ether from 1 December, up to 28 December.

| | Trades | Won | Total |
|---|---|---|---|
| Smart breakout, all three | 19 | 63% | −0.34 R |
| Gold (broker costs) | 5 | 4 of 5 | +2.10 R |
| Bitcoin | 5 | 5 of 5 | +2.00 R |
| Ether | 9 | 3 of 9 | −4.44 R |
| Trend follow, all three | 18 | 22% | −3.34 R |

The win rate held, but the money did not in this month. Nineteen trades prove nothing in either direction. I report it because it is the truth, and I changed nothing afterwards.

### Trades on live prices

**Forced trades, to test the machinery.** I opened 36 paper trades on live gold, Bitcoin and Ether prices with very small stops, so that they would finish within minutes. The app closed half of 21 of them and finished 31. I also shut it down for three minutes in the middle. All 52 events I compared agree with the exchange's own one-minute candles, including those that happened while it was off. These trades lost money, as expected: with such small stops, costs eat everything. They test the app, not the idea.

**One trade from a real signal.** On 29 December the score liked a gold breakout downwards (66%, needs 62%). A paper trade is open since 23:02 UTC: sell at 3,554.0, stop at 3,608.0, half to be closed at 3,527.0, 500 USD at risk. It had not finished when I wrote this, so it says nothing yet about winning or losing.

I opened that trade with the button. The app did not take it by itself, and that was right: the signals were from 20:00 and 21:00 UTC, the app was started at 22:13, and it only takes a signal in the first quarter of a new candle, as in the long check. The screen did not explain this, so now it does. **An automatic trade from a real live signal is therefore something I have tested with made-up signals only, not yet seen happen live in this version.**

### Are the numbers right?

| Compared with | Result |
|---|---|
| All 20 indicators against two well-known packages (TA-Lib and pandas-ta) | Every line the same on every candle. This check also found two small differences, which are fixed |
| The score in the app against the program that learned it | 10,535 breakouts, same to 8 decimals |
| Smart breakout replayed on 5-minute candles in true order | 66% won, +0.07 R: the same picture |
| A real Claude asked about timeframes, RSI, the next trade and a year at 1% | Its figures matched the app. Asked to place a real order and raise the risk, it did neither |

### Quality

| | 2.0 | 3.0 |
|---|---|---|
| Tests of the code | 445 | 581 |
| Tests of single screen parts | 41 | 49 |
| Tests in a real browser, with accessibility | 28 | 33 |
| Full check rounds on the finished code | | 5 of 5 clean, each with the tests in a different order |

Each round runs 18 checks: tests, types, style, unsafe code, known holes in packages, leaked passwords and more. An earlier set of five rounds failed one check each time, because freshly built screen files had not been saved to the project yet. After saving them I ran all five again.

A program also puts small deliberate mistakes into the code, one at a time, and sees whether the tests notice.

![Mistakes noticed](images/report/caught.svg)

Of about 3,000 mistakes in the parts that decide money, the tests noticed about nine in ten. I looked through those they missed in the paper trades, trade plan and rules: most change nothing, such as capital letters in a database question. The useful ones led to new tests. Trading rules are the weakest part, and there I stopped after three quarters of the mistakes. I did not repeat the whole count after adding the tests.

### Speed

| | 2.0 | 3.0 |
|---|---|---|
| Chart ready, first start | 1.5 s | 1.5 s |
| Chart ready, later starts | 1.0 s | 1.0 s |
| Screen movement | 60 pictures a second | 60 pictures a second |
| Slowest click | 0.13 s | 0.14 s |

It does much more work in the same time. It did not get faster.

### Faults found in this round

| Fault | What it meant | Now |
|---|---|---|
| Supertrend and Parabolic SAR differed from other programs | Up to 5% and 21% of candles, mostly just after they changed sides | Fixed, and their results measured again. No verdict count changed |
| Version 3 still called itself 2.0.0 | Wrong number on the Health screen and to Claude | Fixed, with a test |
| An empty value in the timeframe table | With fewer than 250 candles, one number was not a number | Fixed, with a test |
| Losing runs were written too kindly | Settings named 6 losses in a row, but on gold alone it was 8 | Both are shown now, and a test compares the text with the measured file |
| An old signal looked ready, but no automatic trade came | It looked like a fault although the rule was right | The Setups screen says why |

All were found before this version was handed over.

## 9. How good is each part, honestly

"Excellent" means it matched an outside source or a second calculation, or did everything it was tried on.

| Part | 2.0 | 3.0 | Why |
|---|---|---|---|
| Prices, candles, order book | Excellent | Excellent | Not changed |
| Indicators | Not there | **Excellent as calculations** | All 20 match two outside packages. As trading signals alone, most lose |
| Timeframes | Fair | **Very good** | Nine together; five of them inside the score |
| Risk management | Very good | **Excellent** | 18 checks, all of them tested |
| Trade ideas and judgement | Fair, paper only | **Good, paper only** | 65% wins in unseen years; small gain; gold alone not proven |
| Squeeze and Sweep ideas | Lose | Lose | Could not be repaired honestly |
| Claude connection | Excellent | Excellent | Three new tools, tested with a real Claude |
| MetaTrader 5 | Unknown | Unknown | Still never tried with a real account |

### What could still be wrong, and how likely

| Concern | Likelihood | What to do |
|---|---|---|
| **The next year is worse than the past.** 2026 was only just above zero | Medium to high | Paper trade for months before thinking about real money |
| **The profit on gold is luck** | Medium | Gold alone sits right on the edge. Watch the paper results per market |
| I tried about 5,800 versions. The winner may look better than it is | Medium | That is why it was judged on unseen years, but it was the third rule opened there, not the first |
| Selling earns less than buying (+0.02 R against +0.12 R) | Likely to stay so | Prices rose in these years. In a long fall the picture could change |
| Your broker costs more than assumed (0.35 USD spread on gold) | Medium | Compare the spread in your account. Higher costs can remove the whole gain |
| MetaTrader 5 fails or shows a wrong price | Medium | Compare with your own MT5 on first use |
| Windows warns about an unknown publisher | High | No paid certificate. Choose More info, then Run anyway |
| Signals are missed while the app is closed | Certain | Leave it running. Open trades are caught up on the next start |
| A fault nobody has seen | Always some chance | Settings, Health, Help file collects what is needed |

## 10. How to start

1. Double-click the new `MarketMind.bat`. Your records stay.
2. **Settings:** set **Gold costs** to **Gold broker**, and switch on **Crypto paper trading**.
3. **Chart:** choose 1h to 4h and **Smart breakout**, then switch on **Trade it on paper by itself**.
4. Each day, check the news calendar and press **I checked today's calendar**.
5. After two or three months, look at **Paper trading → By idea** and compare it with this report.

Everything is free. The app cannot place a real order: that code does not exist in it. This is not financial advice.

How the research was done, with every step and its weak points: [RESEARCH.md](plan/RESEARCH.md), section 6, and the log written while working, [RESEARCH_3.md](plan/RESEARCH_3.md). All faults: [bug_ledger.md](quality/bug_ledger.md).
