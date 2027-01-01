"""The newer indicators against a second, plain version of each rule, written here candle by candle."""

from __future__ import annotations

import math
from datetime import UTC, datetime
from itertools import pairwise

import numpy as np
import pytest

from marketmind.features import newer
from marketmind.features.indicators import INDICATORS
from tests.test_scorer import walk


def average(x):
    return sum(x) / len(x)


def true_ranges(s):
    out = [s.high[0] - s.low[0]]
    for i in range(1, len(s)):
        out.append(max(s.high[i], s.close[i - 1]) - min(s.low[i], s.close[i - 1]))
    return out


def wilder(x, w):
    out = [None] * (w - 1) + [average(x[:w])]
    for v in x[w:]:
        out.append((out[-1] * (w - 1) + v) / w)
    return out


def ema(x, w, start=0):
    out = [None] * (start + w - 1) + [average(x[start : start + w])]
    for v in x[start + w :]:
        out.append(out[-1] + (v - out[-1]) * 2 / (w + 1))
    return out


def turns(side):
    """A signal where the side changes, and none for the very first side."""
    out, last = [], 0
    for x in side:
        out.append(x if x and last and x != last else 0)
        last = x or last
    return out


def half_trend(s):
    side, line, now, ceiling, floor = [0, 0], [None, None], 1, min(s.low[:2]), max(s.high[:2])
    for i in range(2, len(s)):
        high, low = max(s.high[i - 1 : i + 1]), min(s.low[i - 1 : i + 1])
        if now == 1:
            ceiling = max(ceiling, low)
            if average(s.high[i - 1 : i + 1]) < ceiling and s.close[i] < s.low[i - 1]:
                now, floor = -1, high
        else:
            floor = min(floor, high)
            if average(s.low[i - 1 : i + 1]) > floor and s.close[i] > s.high[i - 1]:
                now, ceiling = 1, low
        side.append(now)
        line.append(ceiling if now == 1 else floor)
    return turns(side), [line]


def ut_bot(s):
    size, side, line = wilder(true_ranges(s), 10), [], []
    for i in range(len(s)):
        if size[i] is None:
            side.append(0)
            line.append(None)
            continue
        c, old = s.close[i], line[-1]
        if old is None:
            new = c - size[i]
        elif c > old and s.close[i - 1] > old:
            new = max(old, c - size[i])
        elif c < old and s.close[i - 1] < old:
            new = min(old, c + size[i])
        else:
            new = c - size[i] if c > old else c + size[i]
        line.append(new)
        side.append(1 if c > new else -1)
    return turns(side), [line]


def chandelier(s):
    size, side, line, now = wilder(true_ranges(s), 22), [0] * 22, [None] * 22, 1
    below, above = (max(s.high[:22]) - 3 * size[21], min(s.low[:22]) + 3 * size[21])
    for i in range(22, len(s)):
        under = max(s.high[i - 21 : i + 1]) - 3 * size[i]
        over = min(s.low[i - 21 : i + 1]) + 3 * size[i]
        if s.close[i - 1] > below:
            under = max(under, below)
        if s.close[i - 1] < above:
            over = min(over, above)
        now = 1 if s.close[i] > above else -1 if s.close[i] < below else now
        below, above = under, over
        side.append(now)
        line.append(under if now == 1 else over)
    return turns(side), [line]


def ssl(s):
    side, up, down, now = [], [], [], 0
    for i in range(len(s)):
        if i >= 9:
            high, low = average(s.high[i - 9 : i + 1]), average(s.low[i - 9 : i + 1])
            now = 1 if s.close[i] > high else -1 if s.close[i] < low else now
            up.append(low if now == -1 else high)
            down.append(high if now == -1 else low)
        else:
            up.append(None)
            down.append(None)
        side.append(now)
    return turns(side), [up, down]


def range_filter(s):
    move = [0.0] + [abs(s.close[i] - s.close[i - 1]) for i in range(1, len(s))]
    first = ema(move, 100, 1)
    gap = ema([x or 0.0 for x in first], 199, 100)
    side, line, now = [], [], 0
    for i in range(len(s)):
        if gap[i] is None:
            side.append(0)
            line.append(None)
            continue
        c, r = s.close[i], 3 * gap[i]
        old = line[-1] if line[-1] is not None else c
        new = max(old, c - r) if c > old else min(old, c + r)
        now = 1 if new > old else -1 if new < old else now
        side.append(now)
        line.append(new)
    return turns(side), [line]


def alligator(s):
    middle = [(h + low) / 2 for h, low in zip(s.high, s.low, strict=True)]
    lines = []
    for w, ahead in ((13, 8), (8, 5), (5, 3)):
        line = wilder(middle, w)
        lines.append([None] * ahead + line[:-ahead])
    out, last = [], 0
    for jaw, teeth, lips in zip(*lines, strict=True):
        known = None not in (jaw, teeth, lips)
        now = (1 if lips > teeth > jaw else -1 if lips < teeth < jaw else 0) if known else 0
        out.append(now if now != last else 0)
        last = now
    return out, lines


def day(ts):
    return datetime.fromtimestamp(ts / 1000, UTC).date()


def fair_price(s):
    out, line, paid, amount, was = [], [], 0.0, 0.0, 0
    for i in range(len(s)):
        if i == 0 or day(s.ts[i]) != day(s.ts[i - 1]):
            paid = amount = 0.0
        paid += (s.high[i] + s.low[i] + s.close[i]) / 3 * s.volume[i]
        amount += s.volume[i]
        line.append(round(paid / amount, 8))
        now = 1 if s.close[i] > line[-1] else -1 if s.close[i] < line[-1] else 0
        out.append(now if i and now != was else 0)
        was = now
    return out, [line]


def wave_trend(s):
    typical = [(a + b + c) / 3 for a, b, c in zip(s.high, s.low, s.close, strict=True)]
    middle = ema(typical, 10)
    spread = ema([abs(t - m) if m else 0.0 for t, m in zip(typical, middle, strict=True)], 10, 9)
    raw = [(t - m) / (0.015 * d) if d else 0.0 for t, m, d in zip(typical, middle, spread, strict=True)]
    wave = ema(raw, 21, 18)
    slow = [average(wave[i - 3 : i + 1]) if i >= 41 else None for i in range(len(s))]
    out = [0] * 42
    for i in range(42, len(s)):
        up = wave[i] > slow[i] and wave[i - 1] <= slow[i - 1] and slow[i] < -53
        down = wave[i] < slow[i] and wave[i - 1] >= slow[i - 1] and slow[i] > 53
        out.append(1 if up else -1 if down else 0)
    return out, [wave, slow]


def plain_rsi(x, w):
    up = wilder([max(b - a, 0) for a, b in pairwise(x)], w)
    down = wilder([max(a - b, 0) for a, b in pairwise(x)], w)
    return [None] + [None if u is None else 50 if u + d == 0 else 100 * u / (u + d) for u, d in zip(up, down, strict=True)]


def connors(s):
    c, run, change = s.close.tolist(), [0], [0.0]
    for i in range(1, len(c)):
        if c[i] == c[i - 1]:
            run.append(0)
        elif c[i] > c[i - 1]:
            run.append(max(run[-1], 0) + 1)
        else:
            run.append(min(run[-1], 0) - 1)
        change.append(c[i] / c[i - 1] - 1)
    a, b = plain_rsi(c, 3), plain_rsi(run, 2)
    line = [None] * 101
    for i in range(101, len(c)):
        smaller = sum(x < change[i] for x in change[i - 100 : i])
        line.append((a[i] + b[i] + smaller) / 3)
    out = [0] * 102
    for i in range(102, len(c)):
        out.append(1 if line[i] < 10 <= line[i - 1] else -1 if line[i] > 90 >= line[i - 1] else 0)
    return out, [line]


def narrow_break(s):
    size, out = [h - low for h, low in zip(s.high, s.low, strict=True)], [0] * 7
    for i in range(7, len(s)):
        quiet = size[i - 1] == min(size[i - 7 : i])
        out.append((1 if s.close[i] > s.high[i - 1] else -1 if s.close[i] < s.low[i - 1] else 0) if quiet else 0)
    return out, []


def day_break(s):
    highs, lows, days = {}, {}, []
    for i in range(len(s)):
        d = day(s.ts[i])
        if d not in highs:
            days.append(d)
        highs[d], lows[d] = max(highs.get(d, 0), s.high[i]), min(lows.get(d, math.inf), s.low[i])
    out, up, down, was = [], [], [], (None, 0)
    for i in range(len(s)):
        k = days.index(day(s.ts[i]))
        if k == 0:
            out.append(0)
            up.append(None)
            down.append(None)
            continue
        high, low = highs[days[k - 1]], lows[days[k - 1]]
        now = (k, 1 if s.close[i] > high else -1 if s.close[i] < low else 0)
        out.append(now[1] if now != was else 0)
        was = now
        up.append(high)
        down.append(low)
    return out, [up, down]


def structure(s):
    top = bottom = None
    out, tops, bottoms = [], [], []
    for i in range(len(s)):
        if i >= 10:
            high, low = s.high[i - 5], s.low[i - 5]
            if high > max(s.high[i - 10 : i - 5]) and high >= max(s.high[i - 4 : i + 1]):
                top = high
            if low < min(s.low[i - 10 : i - 5]) and low <= min(s.low[i - 4 : i + 1]):
                bottom = low
        tops.append(top)
        bottoms.append(bottom)
        up = top is not None and s.close[i] > top >= s.close[i - 1]
        down = bottom is not None and s.close[i] < bottom <= s.close[i - 1]
        out.append(1 if up else -1 if down else 0)
    return out, [tops, bottoms]


def gap_return(s):
    size = wilder(true_ranges(s), 14)
    under = over = None
    out, unders, overs, used = [], [], [], set()
    for i in range(len(s)):
        side = 0
        # Looked at before this candle can leave a gap of its own.
        if under and s.low[i] <= under[1] < s.close[i]:
            side = 1
        elif over and s.high[i] >= over[1] > s.close[i]:
            side = -1
        gap = under if side == 1 else over if side == -1 else None
        out.append(side if gap and gap not in used else 0)
        if gap:
            used.add(gap)
        if i >= 13 and s.low[i] - s.high[i - 2] > size[i] / 4:
            under = (i, s.low[i], 1)
        if i >= 13 and s.low[i - 2] - s.high[i] > size[i] / 4:
            over = (i, s.high[i], -1)
        unders.append(under and under[1])
        overs.append(over and over[1])
    return out, [unders, overs]


PLAIN = {
    f.__name__: f
    for f in (half_trend, ut_bot, chandelier, ssl, range_filter, alligator, fair_price, wave_trend, connors, narrow_break,
              day_break, structure, gap_return)
}  # fmt: skip


@pytest.mark.parametrize("seed", [5, 77])
@pytest.mark.parametrize("name", PLAIN)
def test_a_newer_indicator_gives_the_same_as_a_plain_version_of_its_rule(name, seed):
    s = walk(900, seed)
    signals, lines = PLAIN[name](s)
    got = np.nan_to_num(INDICATORS[name].fn(s)).tolist()
    assert got == signals
    assert any(x > 0 for x in signals) and any(x < 0 for x in signals)
    for mine, plain in zip(INDICATORS[name].lines(s).values(), lines, strict=True):
        expected = np.array([np.nan if x is None else x for x in plain])
        np.testing.assert_allclose(mine, expected, rtol=1e-9, atol=1e-8)


def test_look_alikes_are_the_eight_nearest_finished_moments():
    s = walk(700, 4)
    got = newer.look_alikes(s)
    wave = np.array([np.nan if x is None else x for x in wave_trend(s)[1][0]])
    rows = np.column_stack(
        [newer.rsi(s.close, 14), wave, newer.cci_line(s), newer.directional(s, 20)[0], newer.rsi(s.close, 9)]
    )
    first = next(i for i in range(700) if np.isfinite(rows[i]).all())
    assert np.isnan(got[: first + 200]).all() and np.isfinite(got[first + 200 :]).all()
    for now in (first + 200, 400, 551, 699):
        finished = [k for k in range(first, 700, 4) if k + 4 <= now]
        gap = {k: sum(math.log1p(abs(a - b)) for a, b in zip(rows[now], rows[k], strict=True)) for k in finished}
        nearest = sorted(finished, key=gap.__getitem__)
        assert got[now] == sum(np.sign(s.close[k + 4] - s.close[k]) for k in nearest[:8])
