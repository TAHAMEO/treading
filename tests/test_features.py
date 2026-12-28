"""Volatility and structure: checked against a second, plain implementation and for look-ahead."""

import itertools
import math
from dataclasses import replace

import numpy as np
import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from marketmind.core.types import Bar
from marketmind.features import structure
from marketmind.features import volatility as vol
from tests.helpers import START, STEP, random_bars


def slow_reference(bars, window=20, width=2.0, lookback=120):
    """Written separately from the real code, with plain loops."""
    n = len(bars)
    c = [b.close for b in bars]
    mid, up, bw = [math.nan] * n, [math.nan] * n, [math.nan] * n
    for i in range(window - 1, n):
        w = c[i - window + 1 : i + 1]
        m = sum(w) / window
        sd = math.sqrt(sum((x - m) ** 2 for x in w) / window)
        mid[i], up[i], bw[i] = m, m + width * sd, 2 * width * sd / m
    rk = [math.nan] * n
    for i in range(window - 1 + lookback - 1, n):
        w = bw[i - lookback + 1 : i + 1]
        rk[i] = sum(x <= bw[i] for x in w) / lookback
    tr = [bars[0].high - bars[0].low]
    for a, b in itertools.pairwise(bars):
        tr.append(max(b.high - b.low, abs(b.high - a.close), abs(b.low - a.close)))
    at = [math.nan] * n
    at[13] = sum(tr[:14]) / 14
    for i in range(14, n):
        at[i] = (at[i - 1] * 13 + tr[i]) / 14
    return mid, up, bw, rk, at


def test_volatility_matches_second_implementation():
    bars = random_bars(400, seed=3)
    s = vol.to_series(bars)
    v = vol.compute(s)
    mid, up, bw, rk, at = slow_reference(bars)
    np.testing.assert_allclose(v.middle, mid, rtol=1e-10)
    np.testing.assert_allclose(v.upper, up, rtol=1e-10)
    np.testing.assert_allclose(v.bandwidth, bw, rtol=1e-7)
    np.testing.assert_allclose(v.atr, at, rtol=1e-10)
    np.testing.assert_allclose(v.bandwidth_rank, rk, atol=1 / 120 + 1e-9)


def test_hand_worked_band_values():
    closes = [10.0] * 10 + [12.0] * 10
    s = vol.to_series([Bar(START + i * STEP, c, c, c, c, 1) for i, c in enumerate(closes)])
    v = vol.compute(s)
    assert v.middle[-1] == 11
    assert v.upper[-1] == 13
    assert v.lower[-1] == 9
    assert v.percent_b[-1] == 0.75


@settings(max_examples=25, deadline=None)
@given(seed=st.integers(0, 10_000), cut=st.integers(5, 299))
def test_no_look_ahead_in_volatility(seed, cut):
    s = vol.to_series(random_bars(300, seed))
    full, part = vol.compute(s), vol.compute(s.cut(cut))
    for name in full.__dataclass_fields__:
        np.testing.assert_array_equal(getattr(full, name)[:cut], getattr(part, name), err_msg=name)


@settings(max_examples=40, deadline=None)
@given(seed=st.integers(0, 10_000), cut=st.integers(5, 299))
def test_no_look_ahead_in_structure(seed, cut):
    s = vol.to_series(random_bars(300, seed))
    full, trend = structure.compute(s, vol.atr(s), STEP)
    part, trend_part = structure.compute(s.cut(cut), vol.atr(s.cut(cut)), STEP)
    known = int(s.ts[cut - 1]) + STEP
    seen = [replace(e, ended_ts=e.ended_ts if e.ended_ts and e.ended_ts <= known else None) for e in full]
    assert [e for e in seen if e.confirm_ts <= known] == part
    np.testing.assert_array_equal(trend[:cut], trend_part)


def test_structure_events_are_never_confirmed_before_they_happen():
    s = vol.to_series(random_bars(500, 9))
    events, _ = structure.compute(s, vol.atr(s), STEP)
    assert {e.kind for e in events} >= {"SWING_HIGH", "BOS", "CHOCH", "SWEEP_LOW", "FVG", "ORDER_BLOCK"}
    assert all(e.confirm_ts >= e.event_ts + STEP for e in events)
    assert all(e.confirm_ts == e.event_ts + 3 * STEP for e in events if e.kind.startswith("SWING"))


def bars_from(rows):
    return [Bar(START + i * STEP, *r, 1.0) for i, r in enumerate(rows)]


def test_hand_worked_sweep_then_break():
    rows = [(10, 11, 9, 10), (10, 12, 9, 11), (11, 15, 10, 12), (12, 13, 10, 11), (11, 12, 10, 11),
            (11, 16, 10, 14), (14, 17, 13, 16)]  # fmt: skip
    s = vol.to_series(bars_from(rows))
    events, trend = structure.compute(s, vol.atr(s), STEP)
    kinds = [(e.kind, e.price, e.confirm_ts) for e in events]
    assert ("SWING_HIGH", 15, START + 5 * STEP) in kinds
    assert ("SWEEP_HIGH", 15, START + 6 * STEP) in kinds
    assert ("BOS", 15, START + 7 * STEP) in kinds
    assert trend.tolist() == [0, 0, 0, 0, 0, 0, 1]


def test_forming_bar_is_ignored():
    bars = random_bars(200)
    forming = replace(bars[-1], ts=bars[-1].ts + STEP, close=9999, high=9999, closed=False)
    assert len(vol.to_series([*bars, forming])) == 200


@pytest.mark.parametrize("n", [0, 1, 2, 13, 19])
def test_short_history_gives_unknown_not_zero(n):
    s = vol.to_series(random_bars(n))
    v = vol.compute(s)
    assert np.isnan(v.middle).all() and np.isnan(v.percent_b).all()
    assert vol.band_state(s, v) == "UNKNOWN"
    structure.compute(s, v.atr, STEP)


def test_flat_prices_do_not_divide_by_zero():
    s = vol.to_series([Bar(START + i * STEP, 5, 5, 5, 5, 0) for i in range(200)])
    v = vol.compute(s)
    assert np.isnan(v.percent_b).all()
    assert (v.bandwidth[19:] == 0).all()


def test_band_states():
    quiet = [Bar(START + i * STEP, 100, 100 + 5, 95, 100 + (3 if i % 2 else -3), 1) for i in range(150)]
    calm = [Bar(START + (150 + i) * STEP, 100, 100.2, 99.8, 100 + (0.1 if i % 2 else -0.1), 1) for i in range(30)]
    s = vol.to_series(quiet + calm)
    assert vol.band_state(s, vol.compute(s)) == "SQUEEZE"
    jump = [Bar(START + 180 * STEP, 100, 112, 100, 111, 1)]
    s = vol.to_series(quiet + calm + jump)
    assert vol.band_state(s, vol.compute(s)) == "RELEASE_UP"
