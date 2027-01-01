# Version 4: the plan, the log and the results, as they were written

This file was written while the work was going on. Each part was written before the results below it were seen, except where it says so.
The programs are in the folder `lab` with names that begin with `v4_` (as text, because they are not part of the app). "R" is the amount risked.

```text
Written 1 Jan 2027, before any result below was seen. Owner's goal: win rate from 65% to 70, 80 or 90%, real news analysis, predictions.

DATA   SEARCH part as in version 3: gold and currencies before 2019, Bitcoin and Ether before 2022. All choices are made here.
       SECOND-LOOK part: 2019-2026 (crypto 2022-2026). Version 3 already opened it for three rules. Everything judged there now is a further
       look and is called that.
       NEW part: markets never used in this project for choosing anything: Nasdaq 100, USDCAD, USDCHF, NZDUSD and eight coins (SOL BNB XRP
       ADA DOGE LTC LINK AVAX). The finished rule is run there once, at the end.
NEWS   Forex Factory history 2007 to April 2025, gold headlines 2016 to 2026.

Q1 WIN RATE DIAL. Same entries, exits that give 50% to 95% wins. What is left after costs at each win rate?
Q2 BETTER SCORER. More inputs (many indicators on five timeframes, other markets, hour, time to news) and boosted trees against the logistic
   scorer, walk-forward by year. A new scorer replaces the old one only if it wins in the search part by a clear margin in most years.
Q3 TWENTY NEW INDICATORS, same table and same exit as the first twenty.
Q4 NEWS. How far does gold move around each release, do trades opened shortly before news do worse, does the surprise tell the direction afterwards?
Q5 HEADLINES. Does a day's headline tone say anything about the next hours?
Q6 PREDICTION. Chance of up over the next 1, 4, 12, 24 hours and the likely range. Measured: hit rate, whether 60% really means 60%, share inside the range.
Q7 SQUEEZE AND SWEEP with the scorer and the early half.
Q8 OTHER KNOWN IDEAS: opening range, previous-day high and low, intraday momentum, return to the average in calm markets, gold against silver and dollar.

RULES FOR A "HIGH WIN RATE" MODE. Chosen in the search part only: win rate at least 70% (or 80%), at least 300 trades, average after costs above
zero in both halves, 90% low end above zero. Then judged once on the second-look part: PASS only if the average is above zero and the 95% low end
is above zero. If it is above zero but not proven, it may be offered with exactly those words. If it is below zero, the app shows it but never trades it.
At most three finished rules may be judged there.

LOG (1 Jan 2027, search part only)
FAULT FOUND: HistData times are New York local time, not fixed winter time as its own page says. In summer all spot gold, currency and index
candles of version 3 were stamped one hour late, so 2h, 3h, 4h and daily candles were cut at other hours than the app's. Found because gold
jumped one hour after the news. Fixed; version 3 measured again with nothing else changed: Smart breakout 1,133 trades, 65.6%, +0.083.
Looks so far: win-rate table (4 scores x 11 targets), 4 scorers, 3 mixtures, 4 other signal families x 2 scorers, 50 cells of the joint table.
Seen: a high win rate keeps money only with a high score. Opinions of 39 indicators do not improve the scorer. Other markets and news times
were dropped from the scorer because the app cannot know them for the past. Sweeps lose with every scorer. Squeezes work on crypto only.
Dips inside a trend, which lost without a scorer, are ahead with one.

FROZEN before opening 2019-2026 (crypto 2022-2026) again
SCORER 4   Two scorers, averaged on the log-odds scale: (a) logistic, the ten inputs of version 3, learned again on the corrected times;
           (b) 250 boosted trees of 15 leaves on 47 inputs the app knows live. Label: does 0.5 R come before the stop. Learned on signals of
           11 markets, 30m to 4h, whose trades ended before 2019 (crypto 2022). One pair for breakouts (ranges of 20, 55, 120), one for dips.
ENTRY      1h 2h 3h 4h. Breakout of any of the three ranges with mixed score >= 0.70, or a dip (RSI 2 below 10 above the 200 average, mirrored)
           with tree score >= 0.72. Stop 3 ATR. One trade at a time per market. Costs as in the app, at most 25% of the stop.
RULE H80   everything off at 0.33 R.     Search part: 84% won, +0.092.
RULE H75   everything off at 0.5 R.      Search part: 77% won, +0.122.
MAIN TEST  gold at broker costs + BTC + ETH. PASS: average above zero and 95% low end above zero. Shown beside it: each group, each year, no
           scorer, scorer learned again each January, and the whole dial 0.15 to 1 R.
NEW PART   then the same on Nasdaq, USDCAD, USDCHF, NZDUSD and eight coins, which nobody has looked at. Currencies were weak in the search part
           ("others" +0.01 to +0.05), so little is expected there.
No third rule will be judged unless written here first.

RESULT, second-look part (gold 2019-2026, BTC and ETH 2022-2026), frozen scorer, run once
H80  1,960 trades, 79.5% won, +0.028 R, 95% range -0.000 to +0.055.  NOT PASSED (the low end is not above zero).
H75  1,672 trades, 72.2% won, +0.048 R, 95% range +0.007 to +0.087.  PASSED.
Both are about a third to 40% of what the search part promised. Gold alone is not proven in either (+0.020 and +0.025, ranges include zero).
Without the scorer the same signals lose: 75.0% won and -0.037 R at the near target. A high win rate by itself is not a profit.
The dial shows the price of a high win rate: 88.8% won is -0.004 R, 72% is +0.048, 58% is +0.120, 48% is +0.146.
No rule or threshold is changed because of these numbers.

BEFORE THE NEW-MARKET RUN (written first): main figure is the years after the learning years (2019 on; coins 2022 on), because older years of these
markets ran side by side with markets the scorer learned from. Older years are shown beside it. Groups: 8 coins, 3 currencies, Nasdaq. Run once.

RESULT, new markets (8 coins, 3 currencies, Nasdaq), run once, frozen scorer, nothing changed afterwards
Years after learning (main): H80 6,722 trades, 77.0% won, +0.004 R, 95% -0.015 to +0.024.  NOT CONFIRMED.
                             H75 5,838 trades, 69.2% won, +0.015 R, 95% -0.013 to +0.041.  NOT CONFIRMED.
   Same signals without the scorer: -0.034 R both. The scorer helps (about +0.05 R a trade) but on these markets only to about zero.
   Nasdaq alone is ahead in H75 (+0.054, +0.003 to +0.101); one of four groups, so it may be luck. Coins +0.010, currencies +0.007: nothing.
Older years: H75 72.8%, +0.075 (+0.050 to +0.099). Markets like these moved alongside the markets the scorer learned from, so this is weaker proof.
The edge is smaller in recent years than in old ones, on every group.
DECISION   H75 is offered for gold, BTC and ETH only, named "High win rate", with these words: passed on 2019-2026 on its own markets, not confirmed
           on 12 other markets, gold alone not proven. H80 is shown in the table and not offered. 90% is shown as a losing choice. Smart breakout
           (65.6%, +0.083) stays the default because it earns more for each trade. half5 with the new scorer (67.2%, +0.101) was only a line beside
           the test, not a rule written first, so it changes nothing.

Q6 PREDICTION, written before results. Markets gold, BTC, ETH. Once each hour: chance that the price is higher after 1, 4 and 24 hours, and the range
it should stay in with 50% and 80% chance. Learn on the search part only. Judge on the second-look part: share of right directions against
always guessing the more common side, Brier score against that same guess, and how often the price really ended inside the range.
If direction is not better than the plain guess, the app says "no direction can be seen" and shows the range only.

RESULT Q6 (second-look part, one look, 3 markets x 3 horizons)
Direction 1h: gold 51.2% right (always up 50.5%), Bitcoin 54.1%, Ether 54.0%. 4h: 51.6 / 53.9 / 52.8. 24h: 53.1 / 49.4 / 50.3, no better than the plain guess.
Surest tenth: 1h 54.5 / 59.3 / 58.1, 4h 55.7 / 60.4 / 59.9. But the average move won is 1 to 3 hundredths of a percent, less than any fee.
Range: the 80% range held 78.7 to 81.5% of the time, the 50% range 48.0 to 54.5%.
DECISION   The app shows the range always. It shows the direction for 1h and 4h with its real hit rate, says it is too small to trade alone, and for 24h says no direction
           can be seen. Gold 1h is shown as "almost a coin flip" (its Brier score is worse than the plain guess).
RESULT Q8 (search part, 12 cells) opening range London and New York, previous day high/low broken or failed: every one loses (-0.013 to -0.062 R). Not added.
RESULT Q4 gold moves 5.3 times as much as usual in the half hour after a Fed statement, 2.9 times after jobs, 1.5 after CPI. The surprise explains the first move
           68% of the time for jobs, 60% for core CPI, but nothing afterwards (40 to 59% follow-through, within luck).
           Trades taken within an hour before news: gold 71% won +0.040 (85 trades), currencies 63% -0.082, crypto 93% +0.368 (85): no clear reason to change the 30 minute block,
           which stays because of the spread, 8 to 9 times normal at the release.
RESULT Q5 27,706 headlines 2016-2026 (measured again after the words for "headwind" and "tailwind" were added). 2,397 of them say that gold rose or
           fell, and 66.7% agree with that day's price (73.3% on days that moved over 0.5%). All headlines of a day together, 885 days with a clear
           tone: same day 70.1%, next day 55.0%, when gold rose on 53.1% of those days anyway. A reader that learned its own words did no better (52.8% against 53.8%).
           Headlines explain today. They do not tell tomorrow. They are shown for reading and never change a score.
RESULT Q7 Sweeps lose with every scorer and exit. Squeezes lose on gold. Both stay as lessons, never traded.

LAST LOOK, NEW PRICES, run once after everything was finished: gold from 13 November, Bitcoin and Ether from 1 December, to 31 December 2026.
   Smart breakout 21 trades, 62% won, +0.05 R in total. High win rate 24 trades, 67% won, -0.37 R. Trend follow 20 trades, 25% won, -2.93 R.
   Gold from 13 November comes from OKX, scaled to the spot price (5-minute changes agree 0.98). Smart breakout and Trend follow had been seen on most
   of these days in version 3. Nothing was changed because of these numbers.
```
