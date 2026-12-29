# Bug ledger

Severity: S1 could cause wrong money numbers or a false ELIGIBLE; S2 wrong result or crash in normal use; S3 wrong in an edge case; S4 cosmetic.

| Id | Severity | Found by | What was wrong | Root cause | Test that guards it | Status |
|---|---|---|---|---|---|---|
| 1 | S1 | odd-number test | A setup with an infinite target was ELIGIBLE | The level check compared order only, and infinity passes a comparison | `test_odd_numbers_never_pass` | fixed |
| 2 | S1 | odd-number test | Negative open risk was accepted, hiding real risk | The limit check only looked at the upper side | `test_odd_numbers_never_pass` | fixed |
| 3 | S3 | band-state test | A breakout from a quiet spell was still called a squeeze | The squeeze test ran before the release test | `test_band_states` | fixed |
| 4 | S2 | API test | The Setups screen failed whenever a real setup existed | A numpy number was turned into text as `np.float64(...)` | `test_every_page_answers_with_strict_json[setups]` | fixed |
| 5 | S2 | long practice run | Practice candles were marked missing after a minute | A trade opened the new candle before the old one was closed | `test_demo_runs_for_hours_without_a_gap` | fixed |
| 6 | S2 | screen test, network cut | The screens froze on old numbers when the internet dropped, though the app itself was still running | The data library stops asking when the browser says "offline" | `a lost server is announced and live numbers are cleared` | fixed |
| 7 | S3 | screen test | The reason typed for your own trade did not appear as its journal note | It was stored only as the setup's reason | `first visit: guide, practice money, own trade, close, journal` | fixed |
| 8 | S3 | accessibility scan | Amber text was too pale on the light theme | Colour chosen for marks, not for small text | `gallery in light works, fits and is accessible` | fixed |
| 9 | S3 | looking at the screens | Panel fonts were blocked in the browser | The build put a small font inside the style sheet, which the safety policy refuses | every screen test fails on a console error | fixed |
| 10 | S2 | reading the code while writing tests | The expected range disappeared after midnight and after every restart | It was worked out only when history was downloaded | `test_the_days_range_is_worked_out_by_itself` | fixed |
| 11 | S3 | start-up test | If another program used the same port, the window closed with a technical error | Nothing checked the port first | `test_a_second_start_opens_the_first_instead` | fixed |
| 12 | S1 | unused-package check | The whole `marketmind/data` folder was missing from the repository, so nobody else could have run the app | A line in `.gitignore` meant for downloaded data also matched the code folder | `test_a_fresh_copy_has_every_file` | fixed |
| 13 | S1 | GitHub check on a clean Windows | `MarketMind.bat` stopped at step 1 on some computers | It used a PowerShell command that cannot always be loaded | the "MarketMind.bat installs and starts" check | fixed |
| 14 | S2 | adversarial review | Chart times were in UTC while the rest of the app used local time, so candles looked 5 hours early in Karachi | The chart library labels its axis in UTC unless told otherwise | `labels the time axis in local time, and daily candles by their own date` | fixed |
| 15 | S2 | looking at the screens with real data | A Bitcoin setup, and practice setups, showed the result of a gold study | The newest study was matched by idea and candle length only, not by market | `test_a_study_is_only_shown_on_the_market_it_tested` | fixed |
