# Version 5: the plan, written before the work

Source: the 5.0 master prompt of 1 January 2027. The Word document it names (MarketMind-5.0-Upgrade-Specification) was **not** among the files,
so its lists F01–F10 and A01–A13 could not be read. The rules written out in the prompt itself are used. Nothing is claimed about the missing lists.

Version 4 is upgraded in place on the same branch. Stricter rules that already exist stay.

## Decisions where the prompt and the app, or two wishes, disagree

| Question | Decision |
|---|---|
| "Turn 20 dollars into 100 in one day, and do not stop until it does" | Measured, not chased. A rule that is changed until one lucky day shows 100 has learned that day, nothing else. The app shows how often it happens on real past days and how often the 20 is lost, and runs a 20-dollar **paper** account at the normal limits. |
| Real orders | Never. There is no code that can send one. |
| Limits for new users | The prompt's careful start: 0.25% a trade, 1% a day, 3% a week, 1% open, 8% full stop, with a warning at 5%. An existing owner keeps the saved settings. |
| "0.50% cap per linked group" | The app is stricter: a second trade the same way in a linked market is refused. Kept, and the cap is added for trades in opposite directions. |
| Champion and challenger | The model in the app stays frozen. A challenger may only run beside it. Only the owner can promote it, and only after the evidence the prompt asks for (90 days and 200 trades, or forecasts for a forecast model). |
| Language model | Optional and local (Ollama). Without one the same facts are put in ready sentences. It can never change a number: an answer with a number that is not in the facts is thrown away. |

## Questions for the lab, and how each is judged, written before any result

Data: 5-minute prices. Learning part: gold before 2019, Bitcoin and Ether before 2022. Later years were already looked at in versions 3 and 4, so
everything measured there now is one more look, not a fresh proof.

- **L1 — 20 to 100 in one day.** Every UTC day of the later years. Start with 20. Stop at 100, when a smallest trade no longer fits, or at the end of the
  day. Plans: (a) Smart breakout, risking 1, 2, 5, 10, 25, 50% per trade; (b) one all-in trade a day whose target is four times the stake, at 00:00,
  08:00 or 13:30 UTC, direction by the trend, or by a coin. Report the share of days at 100, the share that lost at least half, and the average end
  value. In a fair game without costs no plan can reach 100 more than 20% of the time. Nothing is tuned.
- **L2 — how long 20 takes to become 100** with Smart breakout's own measured trades at 0.5, 1 and 2% a trade (10,000 drawn histories, whole months).
- **L3 — costs at 1, 1.5 and 2 times** for the five ideas.
- **L4 — the control from the prompt**: 55-hour range, entry at the next open, stop 1.5 ATR, target 1 R or 1.5 R, out after 24 candles. Then one change
  at a time: wait for a retest, size by volatility, skip wide spreads.
- **L5 — forecasts in three parts (up, flat, down)** for 1, 4 and 24 hours. "Flat" is a move smaller than a round trip's costs or a quarter of the usual
  move, whichever is bigger. Against: always the commonest answer, the last move again, past shares by hour, logistic. Judged by log loss and Brier.
  The price range against a plain ATR range and rolling quantiles, by interval score. The middle price against "no change", by mean error.
- **L6 — market states** (trend, breakout, range, stressed, unknown): does letting Smart breakout trade only in some states help, at equal risk?
  Thresholds from the learning part only. Also a two-state hidden Markov filter.

A change goes into the app only if it is better in the learning part **and** not worse later. Everything else is written down as it came out.
