import pytest
from hypothesis import given
from hypothesis import strategies as st

from marketmind.book.sync import BookState, OrderBook, WallTracker
from marketmind.core.types import Trade
from marketmind.features.orderflow import FlowStore, session_vwap, volume_profile
from tests.helpers import START, random_bars

BIDS = [(99.0, 1.0), (98.0, 2.0)]
ASKS = [(101.0, 1.5), (102.0, 3.0)]


def fresh() -> OrderBook:
    b = OrderBook()
    assert b.snapshot(10, 1, BIDS, ASKS)
    return b


def test_updates_change_and_remove_levels():
    b = fresh()
    assert b.update(10, 11, 2, [(99.0, 0.0), (98.5, 4.0)], [(101.0, 9.0)])
    assert b.best() == (98.5, 101.0)
    assert b.top(1) == ([(98.5, 4.0)], [(101.0, 9.0)])


def test_gap_hides_everything_until_a_new_snapshot():
    b = fresh()
    assert not b.update(11, 12, 2, [], [])
    assert b.state is BookState.GAP_DETECTED
    assert b.best() is None and b.top(5) is None and b.imbalance() is None
    assert not b.update(12, 13, 3, BIDS, ASKS)
    assert b.snapshot(20, 4, BIDS, ASKS) and b.usable


@pytest.mark.parametrize(
    "bids,asks",
    [
        ([(101.0, 1)], []),
        ([(99.0, float("nan"))], []),
        ([(-1.0, 1)], []),
        ([(99.0, -2)], []),
        ([(99.0, 0), (98.0, 0)], []),
    ],
)
def test_bad_updates_make_the_book_invalid(bids, asks):
    b = fresh()
    assert not b.update(10, 11, 2, bids, asks)
    assert b.state is BookState.INVALID and b.best() is None


def test_crossed_or_empty_snapshot_is_invalid():
    b = OrderBook()
    assert not b.snapshot(1, 1, [(102.0, 1)], ASKS)
    assert not b.snapshot(1, 1, [], ASKS)
    assert not b.usable


@given(
    st.lists(st.tuples(st.sampled_from(["next", "gap", "drop", "snap"]), st.floats(90, 100), st.floats(0, 5)), max_size=40)
)
def test_never_synced_after_a_gap_without_snapshot(steps):
    b, broken = fresh(), False
    for kind, price, size in steps:
        if kind == "next":
            b.update(b.seq, b.seq + 1, 1, [(price, size)], [])
            broken = broken or not b.usable
        elif kind == "gap":
            b.update(b.seq + 5, b.seq + 6, 1, [(price, size)], [])
            broken = True
        elif kind == "drop":
            b.drop()
            broken = True
        else:
            broken = not b.snapshot(b.seq + 100, 1, BIDS, ASKS)
        assert b.usable == (not broken)
        if broken:
            assert b.imbalance() is None and b.best() is None
        else:
            best = b.best()
            assert best and best[0] < best[1]
            assert -1 <= (b.imbalance() or 0) <= 1


def test_walls_need_size_and_time():
    b = OrderBook()
    bids = [(100.0 - i, 50.0 if i == 3 else 1.0) for i in range(20)]
    asks = [(101.0 + i, 1.0) for i in range(20)]
    b.snapshot(1, 1, bids, asks)
    w = WallTracker()
    assert w.observe(b, 0) == []
    found = w.observe(b, 10_000)
    assert [(x["side"], x["price"]) for x in found] == [("bid", 97.0)]
    b.drop()
    assert w.observe(b, 20_000) == [] and not w.first_seen


def test_flow_totals_and_footprint():
    f = FlowStore(bucket=0.5, decimals=1)
    base = START
    assert f.add(Trade(1, base, 100.1, 2, True))
    assert f.add(Trade(2, base + 1, 100.4, 3, False))
    assert f.add(Trade(3, base + 61_000, 100.6, 5, True))
    assert not f.add(Trade(3, base + 61_000, 100.6, 5, True)), "same trade twice"
    assert not f.add(Trade(4, base, 100, 0, True))
    assert f.running_delta() == [(base, -1), (base + 60_000, 4)]
    bar = f.bars(300_000)[0]
    assert (bar.buy, bar.sell) == (7, 3)
    assert bar.levels == {100.0: [2, 3], 100.5: [5, 0]}
    assert f.large_trades() is None
    f.reset()
    assert f.running_delta() == [] and f.started_ts is None


@given(
    st.lists(
        st.tuples(st.integers(0, 10_000_000), st.floats(1, 5000), st.floats(0.001, 100), st.booleans()),
        min_size=1,
        max_size=60,
    )
)
def test_footprint_always_adds_up_to_the_bar(rows):
    f = FlowStore(bucket=0.5, decimals=1)
    for i, (dt, price, qty, buy) in enumerate(sorted(rows)):
        f.add(Trade(i, START + dt, price, qty, buy))
    for bar in f.bars(300_000):
        assert sum(v[0] for v in bar.levels.values()) == pytest.approx(bar.buy)
        assert sum(v[1] for v in bar.levels.values()) == pytest.approx(bar.sell)
    total = sum(r[2] if r[3] else -r[2] for r in rows)
    assert f.running_delta()[-1][1] == pytest.approx(total, abs=1e-6)


def test_volume_profile_keeps_all_volume_and_70_percent_area():
    bars = random_bars(300)
    p = volume_profile(bars)
    assert p
    assert sum(p.volumes) == pytest.approx(sum(b.volume for b in bars))
    assert p.value_low <= p.poc <= p.value_high
    inside = sum(v for x, v in zip(p.prices, p.volumes, strict=True) if p.value_low < x < p.value_high)
    assert inside >= 0.7 * sum(p.volumes) - 1e-6
    assert volume_profile(bars[:5]) is None


def test_vwap_is_none_without_volume():
    bars = random_bars(20)
    assert session_vwap([], 0) is None
    v = session_vwap(bars, bars[0].ts)
    assert v and min(b.low for b in bars) < v < max(b.high for b in bars)
