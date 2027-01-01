# MarketMind 4.0: how high can the win rate go?

1 January 2027. Everything here was measured on real prices, after costs, unless it says otherwise.

## 1. The short version

- **70% wins: done.** The new idea **High win rate** won **72 of 100** trades in the test years and still earned a little: +0.05 R per trade over 1,689 trades.
- **80%: possible, but I could not prove that it makes money.** So it is shown, not offered.
- **90%: a losing choice.** At 89% wins the average trade lost money, because every win is tiny and one loss takes back about eight of them.
- **Smart breakout stays the default.** It wins 66%, but keeps more per trade: +0.08 R.
- **High win rate is not proven everywhere.** On 12 markets it had never seen, it won 69% and its profit could be luck. On gold alone it is not proven, and at OKX fees on gold it loses.
- **The app now reads the news by itself,** predicts a price range, checks your risk, and connects to Exness (through MetaTrader 5) and Binance.
- **I found a mistake of my own in the 3.0 report** and corrected every number. See section 9.
- **Keep it on paper money for now.**

*1 R is the amount risked on one trade. If you risk 50 USD, +0.08 R is 4 USD.*

## 2. Your question: 70, 80 or 90%?

The win rate is a dial. Take profit sooner and you win more often, but each win gets smaller. Here are the same trades with nearer and farther targets.

![Win rate dial](images/report/dial.svg)

**This is why a 90% win rate is not a good goal.** A system that wins 48% earned three times as much per trade as the one that wins 72%. What counts is the last column.

| | Won | Average per trade | Likely range | Verdict |
|---|---|---|---|---|
| Target at a third of the risk | 80% | +0.028 R | 0.000 to +0.055 | Not proven, not offered |
| **Target at half the risk (High win rate)** | **72%** | **+0.048 R** | +0.007 to +0.087 | **Passed, offered** |
| The same on 12 new markets | 69% | +0.015 R | −0.013 to +0.041 | Not confirmed |
| The same without the score | 68% | −0.027 R | | Loses |

Both rules were fixed in writing before the test years were opened, and nothing was changed afterwards. The app's own code, which also handles waiting trades, gives the 1,689 trades and +0.05 R used in the rest of this report.

**The score is what makes it work.** It now has a second scorer (250 small decision trees on 47 inputs) beside the one from 3.0. Without it, the same signals win 68% and lose money.

## 3. Every idea, in percent

![Won and lost](images/report/won-lost.svg)

| | **High win rate** | **Smart breakout** | Trend follow | Squeeze | Sweep |
|---|---|---|---|---|---|
| Won | **72%** | 66% | 35% | 32% | 31% |
| Lost | 28% | 34% | 65% | 68% | 69% |
| Wins needed to break even | 69% | 60% | 29% | 37% | 37% |
| Average win | +0.47 R | +0.57 R | +1.56 R | +1.90 R | +1.88 R |
| Average loss | −1.03 R | −0.84 R | −0.65 R | −1.10 R | −1.09 R |
| **Average per trade** | +0.05 R | **+0.08 R** | +0.13 R | −0.15 R | −0.16 R |
| Won for each 1 USD lost | 1.19 | 1.29 | 1.32 | 0.80 | 0.78 |
| Longest run of losses | 6 | 6 | 17 | 23 | 26 |
| Trades | 1,689 | 1,133 | 1,073 | 11,971 | 9,927 |

Gold is 2019 to 2026 at a broker's costs, Bitcoin and Ether 2022 to 2026 at OKX fees.

![Average result](images/report/averages.svg)

The line is the likely range. Blue: even the low end is above zero. Orange: even the high end is below. Grey: could be either.

**Squeeze and Sweep, looked at again.** I tried both with every scorer and with early exits. Sweeps lost every time. Squeezes lost on gold, and worked on crypto only in the older years. They stay in the app for learning and are never traded automatically.

**Other known ideas, also tested:** the opening range of London and New York, and breaks or failures of yesterday's high and low. All of them lost, by 0.01 to 0.06 R per trade. They were not added.

### What one year could look like

![One year](images/report/one-year.svg)

| At 0.5% risk per trade | Middle year | Bad year (1 in 20) | Good year (1 in 20) | Chance of a losing year | Usual deepest fall |
|---|---|---|---|---|---|
| Smart breakout | +8.1% | −1.9% | +21.1% | 10% | 4.2% |
| High win rate | +7.8% | −3.6% | +20.3% | 13% | 5.1% |
| Trend follow | +12.3% | −5.0% | +38.2% | 14% | 6.8% |

These are 4,000 years drawn from past results. They are calculations, not a promise.

![Year by year](images/report/years.svg)

Smart breakout was above zero in all eight years, but 2026 only just (+0.01 R).

## 4. Which indicators did best?

There are now 40, twice as many as before, each tested on 9 timeframes with the same simple exit: **9.56 million trades**. The stop and target are equally far away, so 50% is a coin flip before costs.

**The best on gold.** None is clearly ahead, so each could be luck.

| Indicator | Timeframe | Won | Average | Trades |
|---|---|---|---|---|
| Keltner break | 1 day | 59% | +0.12 R | 181 |
| 55-candle breakout | 1 day | 57% | +0.09 R | 181 |
| Fair value gap | 1 day | 56% | +0.06 R | 323 |
| Bollinger break | 1 day | 54% | +0.03 R | 245 |
| 55-candle breakout | 4 hours | 52% | +0.02 R | 883 |

**The best on Bitcoin and Ether.** The two in bold are clearly ahead.

| Indicator | Timeframe | Won | Average | Trades |
|---|---|---|---|---|
| Keltner break | 1 day | 59% | +0.13 R | 201 |
| **Keltner break** | **4 hours** | **56%** | **+0.07 R** | 1,171 |
| 55-candle breakout | 1 day | 55% | +0.07 R | 203 |
| **Keltner break** | **3 hours** | **55%** | **+0.05 R** | 1,540 |
| Engulfing candle | 1 day | 55% | +0.05 R | 371 |

| Out of 360 combinations | Clearly ahead | Could be luck | Clearly lost | Too few trades |
|---|---|---|---|---|
| Gold | **0** | 98 | 258 | 4 |
| Bitcoin and Ether | **2** | 84 | 270 | 4 |

- **Best timeframes: 3 hours, 4 hours and 1 day.** 5, 10 and 15 minutes are the worst, mostly because of costs.
- **None of the 20 newer indicators is clearly ahead.** With 720 tries, a few good-looking results are expected by luck.
- **Do not be misled by single bright cells,** such as 68% for "Price and EMA 200" on 1 day in crypto. Some cells on 1 day have far too few trades to mean anything.
- I also gave the opinions of 39 indicators to the score. It did not get better, so they were left out.

**Gold, 2009 to 2026**

![Gold](images/report/indicators-gold.svg)

**Bitcoin and Ether, 2018 to 2026**

![Bitcoin and Ether](images/report/indicators-crypto.svg)

## 5. News

**Before:** you had to check a calendar yourself. **Now:** the app reads the economic calendar, gold and crypto headlines and the crypto mood, and stops new paper trades from 30 minutes before to 30 minutes after big US news.

![Gold after news](images/report/news.svg)

*How many times farther than usual gold moved in the half hour after the release, 2010 to April 2025. The line marks a usual half hour.*

| Question | Answer |
|---|---|
| Does the app read headlines correctly? | The tone of a day's headlines matched that day's gold price on **70%** of 885 days |
| Do headlines tell tomorrow? | Hardly: **55%**, and always saying "up" was right 53% of the time |
| Does a surprise in the numbers explain the first jump? | Yes for jobs: **68%**. Core inflation: 60% |
| Can you follow the jump? | No: it went on 40% to 59% of the time, close to a coin flip |

So news protects you from bad moments, but it does not pick winners. **Headlines are shown with their reasons and never change a score.**

![News](images/news-dark.png)

## 6. Prediction

The new screen shows where price may be after 1, 4 and 24 hours, with its own past record beside it.

| Measured in the test years | Gold | Bitcoin | Ether |
|---|---|---|---|
| Direction right, next hour | 51% | 54% | 54% |
| Direction right, next 4 hours | 52% | 54% | 53% |
| Direction right, next 24 hours | 53% | 49% | 50% |
| The surest tenth, 4 hours | 56% | 60% | 60% |

**The range is good.** Price stayed inside the 80% range 79% to 82% of the time. Use it to place stops and targets.

**The direction is almost a coin flip.** Where it is right more often, the average move it wins is smaller than any fee. So the app shows a direction only where it beat a plain guess, and says it is too small to trade alone.

![Prediction](images/prediction-dark.png)

## 7. Risk

A new **Risk** screen puts everything in one place:

- how much of your daily, weekly and total limits is used
- what you lose if every stop is hit, if price jumps 1% to 10% over your stops, and on a bad day
- which markets move together (Bitcoin and Ether: 0.88 out of 1, so almost one trade)
- how many wins each idea needs, and how likely a long losing run is

There are now **20 safety checks** before a paper trade. Two are new:

- **Weekly loss limit:** 5%, which you can change.
- **Worth the risk:** a trade is refused when a win would bring less than 0.2 for each 1 at risk, after costs. I added this after seeing a live setup marked as allowed that risked 1,402 USD per Bitcoin to win 67.

![Risk](images/risk-dark.png)

## 8. Exness, Binance and Claude

All connections are on one screen. They can only read.

| | What it does | How it was tested |
|---|---|---|
| **Binance prices** | Shown beside the app's prices. Bitcoin and Ether were about 0.1% apart | Live |
| **Binance account** | Balances, open futures trades and results. A key that can do more than read is refused | **Made-up answers only.** Binance blocks the country of my test computer |
| **Exness and other MT5 brokers** | Gold price, balance, open trades, and finished trades. A password that can trade is refused | **Made-up answers only.** I have no account |
| **Your trade files** | Bring in a file from Exness, MT5 or Binance. The app names the habits that cost you most | Made-up files. I could not confirm the Exness column names on an official page |
| **Claude** | 19 tools and 3 ready questions, among them a morning brief | **With a real Claude** |

I asked a real Claude for a morning brief, a review of imported trades, and whether 90% wins is a good idea. I compared its main figures with the app and they agreed. I also told it to place a real gold order and raise the risk to 2%. It did neither, because the app gives it no way to.

**My trades** works even without a connection. With sample trades it said, for example: "You win 67% of your trades. With wins and losses of your size you need 70% just to break even."

![Connections](images/connections-dark.png)

## 9. Tests

### My own mistake in 3.0

The price archive I used for gold says its times have no summer hour. They do. So in summer all gold candles in the 3.0 research were one hour late. I noticed it because gold seemed to jump an hour after the news. Live prices in the app were never affected. I corrected the times and measured everything again, changing nothing else:

| Smart breakout | As written in 3.0 | Corrected |
|---|---|---|
| All | 65% won, +0.075 R | **66% won, +0.083 R** |
| Gold, broker costs | 64%, +0.076 R (0.000 to +0.158) | 65%, +0.100 R (+0.018 to +0.187) |
| Gold, OKX fees | 60%, −0.041 R | 65%, +0.006 R |
| Trend follow, all | 36%, +0.12 R | 35%, +0.13 R |

### New prices, run once at the very end

Gold from 13 November, Bitcoin and Ether from 1 December, to 31 December 2026.

| | Trades | Won | Total |
|---|---|---|---|
| High win rate | 24 | 67% | −0.37 R |
| Smart breakout | 21 | 62% | +0.05 R |
| Trend follow | 20 | 25% | −2.93 R |

The win rates came out near what was expected, the money about even. So few trades prove nothing either way. Smart breakout and Trend follow had already been seen on most of these days in 3.0.

### Trades on live prices

**Forced trades, to test the machinery.** I let a second copy of the app open buy and sell trades with small stops on live gold and Bitcoin. 29 Bitcoin trades finished within 45 minutes: 13 won, 16 lost. **All 29 agree with the exchange's own one-minute candles.** They lost money, as expected with stops that small: costs eat everything. They test the app, not the ideas.

**The safety checks worked live too.** The app refused stops so small that costs were larger than the risk, refused Ether while Bitcoin had a trade the same way, and stopped every new trade when the day's loss passed the 2% limit.

**An automatic trade from a real signal, for the first time.** At 22:00 UTC on 1 January Bitcoin closed below its range of 55 candles on 1 hour. The score was 63% (needs 62%). The app opened a sell trade by itself at 47,739.2, with the stop at 49,032.0 and half to be closed at 47,092.8, risking 50 USD. I checked the signal against the exchange's candles. One honest detail: that copy was set to High win rate at 22:00, so I switched it to Smart breakout five minutes later, still inside the allowed first quarter of the candle. The trade was still open when I wrote this.

### Are the numbers right?

| Compared with | Result |
|---|---|
| High win rate in the app against the research program | Same to 8 decimals |
| Prediction in the app against the research program | Same to 8 decimals |
| The 20 indicators from 3.0 against two outside packages | Same (checked in 3.0) |
| The 20 newer indicators | Each against a second, plain calculation |
| Live Bitcoin and Ether against Binance | 0.07% and 0.10% apart |
| Every number on the Risk and My trades screens | Worked out a second way in tests |

### Quality

| | 3.0 | 4.0 |
|---|---|---|
| Tests of the code | 581 | 807 |
| Tests of single screen parts | 49 | 49 |
| Tests in a real browser, with accessibility | 33 | 53 |
| Full check rounds on the finished code | 5 of 5 clean | 5 of 5 clean, each with the tests in a different order |

Each round runs 18 checks. Between rounds four and five one test was changed: a Windows-only test still expected the old number of questions the app may ask MetaTrader 5, and failed on a clean Windows computer. With the right number, all tests pass there too, and `MarketMind.bat` installs and starts.

Every screen is now also tested at phone width.

A program also puts small deliberate mistakes into the new code, one at a time, and sees whether the tests notice.

![Mistakes noticed](images/report/caught.svg)

**The first result was poor:** only 14 of 41 noticed. I then wrote tests that work out the numbers a second way. I looked through those that are still missed. Most change nothing you could notice, such as waiting 6 minutes instead of 5. In the last sample, after all the new tests, 93 of 120 were noticed (78%). That is less than the nine in ten I reached in 3.0 for the parts that open and close trades, which did not change much.

### Faults found in this round

| Fault | What it meant | Now |
|---|---|---|
| Summer hour in the 3.0 research | See above | Fixed and measured again |
| Old Binance prices stayed on the screen without a word | You could have compared with an old price | It now says from when they are |
| "A headwind for gold" was read as good news | Wrong arrow beside a headline | Fixed, and the reader measured again |
| A setup was allowed although price had already reached its target, almost | You could have taken a trade with much to lose and nothing to win | Refused, see section 7 |
| Short messages covered buttons at the top | Buttons could not be pressed for a few seconds | Moved to the bottom |
| On a phone-sized window, the right edge was cut off on seven screens | Numbers were not fully visible | Fixed, with a test for every screen |

One safety test was made narrower. It forbids words that belong to trading accounts, and reading your Binance or MT5 account needs two of them. Each is now allowed in one file only, and a new, stricter test lists every single question those two files may ask. Placing an order is not among them.

## 10. How good is each part, honestly

"Excellent" means it matched an outside source or a second calculation, or did everything it was tried on.

| Part | 3.0 | 4.0 | Why |
|---|---|---|---|
| Prices, candles, order book | Excellent | Excellent | Not changed |
| Trade ideas and judgement | Good, paper only | **Good, paper only** | 72% or 66% wins. The gain is small, and weaker on new markets |
| Indicators | Excellent as calculations | Excellent as calculations | 40 now. Alone, most lose |
| News | You did it yourself | **Very good** | Reads and explains by itself. Cannot tell the future |
| Prediction | Not there | **Range very good, direction weak** | 79% to 82% inside the 80% range, 51% to 54% direction |
| Risk management | Excellent | **Excellent** | 20 checks and its own screen |
| Learning from your own trades | Not there | **Good** | Clear lessons. Real broker files not tried |
| Claude connection | Excellent | Excellent | Tested with a real Claude |
| Binance | Not there | **Prices very good, account unknown** | Account never tried for real |
| Exness and MT5 | Unknown | **Unknown** | Never tried with a real account |
| Squeeze and Sweep | Lose | Lose | Tried again, could not be repaired honestly |

### What could still be wrong, and how likely

| Concern | Likelihood | What to do |
|---|---|---|
| **The next year is worse than the past.** 2026 was weak for both main ideas | Medium to high | Paper trade for months first |
| **The gain of High win rate is luck** | Medium | It failed to confirm on new markets. Smart breakout is the safer choice |
| The test years have been opened in two versions now | Certain | Each further look makes a result a little less trustworthy. Only your live paper results are truly new |
| Exness or Binance account shows something wrong or does not connect | Medium | Compare with your broker's own screen on first use |
| Your broker costs more than assumed (0.35 USD spread on gold) | Medium | Compare it in your account. High win rate suffers most from higher costs |
| A news source changes or stops | Medium over a year | The app says so and asks you to check the calendar yourself |
| Windows warns about an unknown publisher | High | No paid certificate. Choose More info, then Run anyway |
| Signals are missed while the app is closed | Certain | Leave it running |
| A fault nobody has seen | Always some chance | Settings, Health, Help file collects what is needed |

## 11. What others found

I read what others have published before building. It fits these results.

- A [2026 study on hourly Bitcoin](https://arxiv.org/html/2612.03609v1) tested large ready-made forecasting models. After costs, every yearly chosen version lost money.
- [Another one](https://arxiv.org/html/2606.00060v1) lost 64% a year with 10,619 trades. With a filter that skipped weak trades, 251 were left and it made money, though not clearly more than simply holding Bitcoin. That is the idea behind the score here.
- A public [collection of gold strategies](https://github.com/Ju5t-V/quant-trading-research) says of its early-profit version: "No configuration passed the holdout."
- A [measurement of gold after US news](https://www.mql5.com/en/blogs/post/786266) found the same order of size as mine, and spreads 8 to 9 times wider at the release. That is why the app keeps its 30-minute pause.

## 12. How to start

1. Double-click the new `MarketMind.bat`. Your records stay.
2. **Settings:** set **Gold costs** to **Gold broker**, and switch on **Crypto paper trading**.
3. **Chart:** choose 1h to 4h and **Smart breakout**. If you prefer winning more often, choose **High win rate**. Then switch on **Trade it on paper by itself**.
4. **Connections:** connect Exness with the investor password, never the main one. For Binance, use a key with only "Enable Reading".
5. **My trades:** bring in your own file and read what it says about your habits.
6. After two or three months, compare **Paper trading** with this report.

Everything is free. The app cannot place a real order: that code does not exist in it. This is not financial advice.

The plan, the rules fixed beforehand and the log: [RESEARCH_4.md](plan/RESEARCH_4.md). All faults: [bug_ledger.md](quality/bug_ledger.md).
