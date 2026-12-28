# Bug ledger

Severity: S1 could cause wrong money numbers or a false ELIGIBLE; S2 wrong result or crash in normal use; S3 wrong in an edge case; S4 cosmetic.

| Id | Severity | Found by | What was wrong | Root cause | Test that guards it | Status |
|---|---|---|---|---|---|---|
| 1 | S1 | odd-number test | A setup with an infinite target was ELIGIBLE | The level check compared order only, and infinity passes a comparison | `test_odd_numbers_never_pass` | fixed |
| 2 | S1 | odd-number test | Negative open risk was accepted, hiding real risk | The limit check only looked at the upper side | `test_odd_numbers_never_pass` | fixed |
| 3 | S3 | band-state test | A breakout from a quiet spell was still called a squeeze | The squeeze test ran before the release test | `test_band_states` | fixed |
| 4 | S2 | API test | The Setups screen failed whenever a real setup existed | A numpy number was turned into text as `np.float64(...)` | `test_every_page_answers_with_strict_json[setups]` | fixed |
| 5 | S2 | long practice run | Practice candles were marked missing after a minute | A trade opened the new candle before the old one was closed | `test_demo_runs_for_hours_without_a_gap` | fixed |
