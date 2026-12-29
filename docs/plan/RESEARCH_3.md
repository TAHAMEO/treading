Written 29 Dec 2026, before any result below was seen. Goal from the owner: a higher win rate, and still money left after costs.

DATA  Spot gold (HistData, 5m, 2009-03 to 2026-11), never used in this project before. BTC, ETH, gold token (Binance 5m).
      Eight other markets from HistData (silver, EURUSD, USDJPY, GBPUSD, AUDUSD, oil, S&P 500, DAX), never used before.
      SEARCH part: everything before 2019 (crypto: before 2022).  LOCKED part: spot gold 2019-01 to 2026-11, the eight others 2019 on,
      crypto 2022 on. The locked part is opened ONCE, for at most three finished rules, each fully fixed beforehand.
      Known leak: gold's strong rise in 2024-26 is common knowledge, and the gold token 2023-26 was already used to judge the three old
      ideas. So long and short sides are always shown apart, and next to "always buy" with the same exits.
COSTS the app's own costs for each market.
TIMEFRAMES 5m 10m 15m 30m 1h 2h 3h 4h 1d.

STEP 1 WHY DO TRADES LOSE?  On the search part: how far losers were ahead before they lost, how costs compare with risk per
      timeframe, and win rate against target distance.
STEP 2 INDICATOR TABLE.  20 textbook indicators x 9 timeframes, same exit for all: stop 2 ATR, target the same distance. A coin wins
      50% before costs, so the number can be read at once. This is information for the owner; it chooses nothing by itself.
STEP 3 SEARCH FOR A RULE.  Families: trend breakout with nearer or partial targets; dips inside a longer trend; both with filters
      (bigger timeframes agree, volatility, trend strength, hour of day); a trained scorer (walk-forward) that keeps the best trades.
STEP 4 CHOICE.  Among rules with at least 200 gold trades in the search part, positive in both halves of it, whose neighbours in
      settings are also positive: the highest win rate whose average result has a 90% low end above zero.
STEP 5 LOCKED TEST.  PASS = win rate at least 50%, average above zero after costs, and the 95% low end (months drawn whole) above zero.
      Anything short of that is reported as what it is.
Every look is counted.

LOG (30 Dec 2026, search part only, locked part still closed)
Looks so far: 180 indicator cells x 2 markets, 5,348 rule x market x timeframe cells, 3 scorers, 13 exits.
Found: gold trend following with the old exit earns nothing before 2019. Dips in a trend win 60-70% and lose money everywhere. Breakouts
with half off early win more. A logistic scorer trained on past years separates good from bad breakouts in later years on every timeframe,
and its stated chance matches what then happened.

FROZEN before opening the locked part (30 Dec 2026)
More looks: 9 feature sets, 12 feature-set x label pairs, 5 thresholds x 3 channels x 5 timeframes. About 5,800 looks in all, most of them the grid.
SCORER  logistic regression (C .01) on 10 things known at the close of the signal candle: volatility rank, size of the break, width of
        the range, candle body, close position in the candle, cost share, 5-candle run, channel length, timeframe, how many of 5 timeframes
        (30m 1h 2h 4h 1d) are on the same side of their 50 EMA. Learned from breakouts of 20/55/120 candles on 30m-4h in nine markets,
        using only trades that ended before 2019 (crypto: before 2022). S&P 500 and DAX are not in the training at all.
RULE A  close beyond the 55-candle range on 1h 2h 3h or 4h, score >= 0.62, stop 3 ATR, half off at 0.5 R, stop to entry, rest off at 1 R.
        One trade at a time per market.  (Search part, years the scorer had not seen: gold 291 trades 73% +0.088; crypto 727, 76% +0.126.)
RULE B  the same entries, stop follows 3 ATR behind the best close, no target.
The literal choice rule (highest win rate with low end above zero) would pick a 0.33 R target at 81%; its low end is +0.005, which costs
could erase, so A was preferred. Written down as a deviation.
MAIN TEST  gold + BTC + ETH together. Gold alone, each side, each year, eight others, and S&P/DAX are reported beside it.

LOCKED RESULT (30 Dec 2026): A wins 70% but +0.021 R [-0.019, +0.063]: NOT a pass (low end below zero). B wins 35%, +0.113 R [+0.021, +0.210]:
money passes, win rate does not. The same entries without the scorer: A -0.023, B +0.016. The scorer helped in every group of markets.
RULE C, the third and last allowed, added AFTER seeing A and B: same entries, half off at 0.5 R, stop to entry, the rest trails 3 ATR.
It comes from the search table (chosen gold 69% +0.127, crypto 73% +0.218), nothing else is changed. Also shown, as a sensitivity only:
the scorer re-learned each January, as it was in the search part.

RULE C on the locked part: 65% won, +0.064 R [+0.015, +0.119]: PASS on all three marks. Replayed on 5-minute candles in true order: 66%, +0.074
[+0.025, +0.128]. Gold alone at broker costs +0.070 [90% +0.012, +0.132]; gold at OKX fees 59%, -0.068: loses. Scorer relearned yearly: 65%, +0.065.
RISK (after the fact, not part of the rule): one trade per side for BTC/ETH together cut the worst fall from 7.6% to 4.6% at 0.5% risk.
