import json
import logging
from datetime import UTC, datetime

import pytest

from marketmind.core import logs
from marketmind.core.clock import gold_market_open, sessions
from marketmind.data.okx import OkxFeed
from marketmind.engine.app import Engine


def ms(text):
    return int(datetime.fromisoformat(text).replace(tzinfo=UTC).timestamp() * 1000)


@pytest.mark.parametrize(
    "when,is_open",
    [
        ("2026-07-10T20:59", True), ("2026-07-10T21:00", False),  # Friday close, summer time
        ("2026-01-09T21:59", True), ("2026-01-09T22:00", False),  # Friday close, winter time
        ("2026-07-11T12:00", False), ("2026-07-12T21:59", False), ("2026-07-12T22:00", True),
        ("2026-07-14T21:30", False), ("2026-07-14T22:00", True),
    ],
)  # fmt: skip
def test_gold_hours_follow_new_york(when, is_open):
    assert gold_market_open(ms(when)) is is_open


def test_sessions_use_local_clocks():
    assert sessions(ms("2026-07-14T13:00")) == ["London", "New York"]
    assert sessions(ms("2026-07-14T07:30")) == ["Tokyo", "London"]
    assert sessions(ms("2026-07-11T13:00")) == []


def test_logs_hide_secrets_and_crash_reports_are_written(tmp_path):
    logs.setup_logging(tmp_path / "logs")
    log = logging.getLogger("marketmind.test")
    log.info("password=hunter2 token: abc", extra={"cid": "c1"})
    try:
        raise ValueError("secret='zzz'")  # pragma: allowlist secret
    except ValueError as error:
        log.exception("bad")
        path = logs.write_crash_report(tmp_path / "crashes", "here", error)
    text = (tmp_path / "logs/marketmind.log").read_text()
    assert "hunter2" not in text and "zzz" not in text and "[hidden]" in text
    assert json.loads(text.splitlines()[0])["cid"] == "c1"
    report = json.loads(path.read_text())
    assert report["where"] == "here" and "zzz" not in json.dumps(report)


async def test_a_crashed_part_blocks_the_gate_and_leaves_a_report(tmp_path):
    e = Engine(tmp_path, online=False)

    async def boom():
        raise RuntimeError("bug")

    import asyncio

    e._spawn("thing", boom)
    await asyncio.sleep(0.05)
    assert any("thing" in x for x in e.system_errors(0))
    assert list((tmp_path / "crashes").glob("*.json"))
    await e.stop()


async def test_a_lost_connection_is_retried_and_hides_the_book(tmp_path, monkeypatch):
    import asyncio

    e = Engine(tmp_path, online=False)
    state = e.states["XAU-PERP"]
    state.connected = True
    state.book.snapshot(1, 1, [(1.0, 1)], [(2.0, 1)])
    f = OkxFeed(state, None)
    calls = []

    async def fail():
        calls.append(1)
        raise OSError("no network")

    async def no_wait(_):
        if len(calls) >= 3:
            raise asyncio.CancelledError

    monkeypatch.setattr(f, "_socket_once", fail)
    monkeypatch.setattr("marketmind.data.okx.asyncio.sleep", no_wait)
    with pytest.raises(asyncio.CancelledError):
        await f._socket_loop()
    assert len(calls) == 3 and not state.connected and state.book.best() is None
    assert "Cannot reach OKX" in state.message
    await e.stop()
