"""The local server, the Claude connection and the safety scan."""

import ast
import io
import json
import re
import zipfile
from decimal import Decimal
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from marketmind.api import claude_setup, mcp_server, views
from marketmind.api.server import create_app
from marketmind.engine.app import Engine

HEADERS = {"X-MarketMind": "1"}
SRC = Path(__file__).parent.parent / "marketmind"


@pytest.fixture(scope="module")
def client(tmp_path_factory):
    engine = Engine(tmp_path_factory.mktemp("data"), online=False)
    with TestClient(create_app(engine), base_url="http://127.0.0.1:8750") as c:
        c.engine = engine
        yield c


def send(client, name, n, /, **payload):
    return client.post("/api/commands", json={"id": f"api-test-{n}", "type": name, "payload": payload}, headers=HEADERS)


@pytest.mark.parametrize(
    "path",
    ["overview", "chart/DEMO-GOLD/15m", "chart/XAUUSD/1d", "flow/DEMO-GOLD/5m", "heat/DEMO-GOLD", "live/XAUUSD",
     "evidence/DEMO-GOLD/1h", "evidence/XAUUSD/1d", "setups", "paper/PRACTICE", "paper/PAPER", "records", "research",
     "large-traders", "diagnostics", "claude", "history-check/XAU-PERP",
     "indicator-lines/DEMO-GOLD/15m/macd", "indicator-lines/XAUUSD/1h/engulfing"],
)  # fmt: skip
def test_every_page_answers_with_strict_json(client, path):
    r = client.get(f"/api/{path}")
    assert r.status_code == 200, r.text
    json.loads(r.text, parse_constant=lambda x: pytest.fail(f"{x} in the output"))


@pytest.mark.parametrize(
    "path", ["chart/NOPE/15m", "chart/DEMO-GOLD/2m", "indicator-lines/DEMO-GOLD/15m/magic", "nothing", "export/settings.csv"]
)
def test_unknown_things_are_refused(client, path):
    assert client.get(f"/api/{path}").status_code in (404, 422)


def test_other_websites_are_refused(client):
    assert client.get("/api/overview", headers={"Host": "evil.example"}).status_code == 403
    assert client.get("/api/overview", headers={"Origin": "http://evil.example"}).status_code == 403
    assert client.post("/api/commands", json={}).status_code == 403
    assert client.get("/api/overview").headers["content-security-policy"].startswith("default-src 'self'")
    with pytest.raises(Exception), client.websocket_connect("/ws/DEMO-GOLD", headers={"Origin": "http://evil.example"}):
        pass


def test_live_socket(client):
    with client.websocket_connect("/ws/DEMO-GOLD", headers={"Host": "127.0.0.1:8750"}) as ws:
        a, b = ws.receive_json(), ws.receive_json()
    assert a["book"]["status"] == "VERIFIED" and len(a["book"]["bids"]) == 25
    seen = {t[0] for t in a["trades"]}
    assert not seen & {t[0] for t in b["trades"]}


def test_money_travels_as_text(client):
    before = Decimal(client.get("/api/records").json()["ledgers"]["REAL_RECORD"]["balance"])
    assert send(client, "ADD_ENTRY", 1, ledger="REAL_RECORD", kind="DEPOSIT", amount="0.1").json()["ok"]
    assert send(client, "ADD_ENTRY", 2, ledger="REAL_RECORD", kind="DEPOSIT", amount="0.2").json()["ok"]
    assert client.get("/api/records").json()["ledgers"]["REAL_RECORD"]["balance"] == str(before + Decimal("0.3"))


def test_calculator(client):
    q = "symbol=XAUUSD&equity=10000&risk_pct=1&entry=3000&stop=2990"
    r = client.get(f"/api/calculator?{q}").json()
    assert (r["volume"], r["loss_at_stop"], r["side"]) == ("0.09", "90.4500", "long")
    assert client.get("/api/calculator?" + q.replace("risk_pct=1", "risk_pct=50")).status_code == 422


def test_export_is_safe_to_open_in_a_spreadsheet(client):
    send(client, "ADD_ENTRY", 3, ledger="REAL_RECORD", kind="DEPOSIT", amount="5", note="=HYPERLINK(1)")
    text = client.get("/api/export/records.csv").text
    assert "'=HYPERLINK(1)" in text
    send(client, "ADD_ENTRY", 4, ledger="REAL_RECORD", kind="FEE", amount="1")
    assert ",-1," in client.get("/api/export/records.csv").text


def test_help_file_has_no_account_details(client):
    r = send(client, "UPDATE_SETTINGS", 5, changes={"mt5_login": 12345678, "mt5_server": "SecretBroker"})
    assert r.json()["ok"]
    z = zipfile.ZipFile(io.BytesIO(client.get("/api/debug-bundle").content))
    everything = b"".join(z.read(n) for n in z.namelist())
    assert b"SecretBroker" not in everything and b"12345678" not in everything


def test_password_is_never_stored_by_the_app(client, monkeypatch):
    saved = {}
    monkeypatch.setattr("keyring.set_password", lambda s, u, p: saved.update({u: p}))
    r = client.post("/api/mt5-password", json={"login": 5, "password": "hunter2-xyz"}, headers=HEADERS)
    assert r.json() == {"ok": True} and saved == {"5": "hunter2-xyz"}
    dump = "\n".join(client.engine.db.iterdump())
    logs = "".join(p.read_text() for p in client.engine.folder.rglob("*.log"))
    assert "hunter2" not in dump + logs


STUDY = {
    "strategy": "squeeze_breakout", "timeframe": "1h", "verdict": "NOT_PROVEN", "chance_real": 0.2,
    "table": {"idea": {"trades": 120, "mean_r": 0.1, "low": -0.1, "high": 0.3, "win_rate": 0.4}},
    "curves": {"idea": [[1, 0.5]]},
}  # fmt: skip


def test_tests_are_listed_in_short_and_opened_one_at_a_time(client):
    n = client.engine.db.execute(
        "INSERT INTO research(ts, symbol, strategy, timeframe, cost_profile, fingerprint, body) VALUES (7,?,?,'1h',?,'f',?)",
        ("XAU-PERP", "squeeze_breakout", "XAUUSD", json.dumps(STUDY)),
    ).lastrowid
    line = client.get("/api/research").json()["results"][0]
    assert line == {
        "id": n, "ts": 7, "symbol": "XAU-PERP", "cost_symbol": "XAUUSD", "strategy": "squeeze_breakout", "timeframe": "1h",
        "verdict": "NOT_PROVEN", "chance_real": 0.2, "trades": 120, "mean_r": 0.1, "low": -0.1, "high": 0.3,
    }  # fmt: skip
    full = client.get(f"/api/study/{n}").json()
    assert full["curves"] == STUDY["curves"] and full["cost_symbol"] == "XAUUSD"
    assert client.get(f"/api/study/{n + 1}").status_code == 404 and client.get("/api/study/x").status_code == 422


async def test_claude_can_only_read(client, monkeypatch):
    monkeypatch.setattr(mcp_server, "_get", lambda path: client.get(path).json())
    server = mcp_server.build()
    tools = await server.list_tools()
    assert len(tools) == 19
    client.engine.db.execute(
        "INSERT INTO research(ts, symbol, strategy, timeframe, cost_profile, fingerprint, body) VALUES (1,?,?,'1h',?,'f',?)",
        ("BTC-PERP", "squeeze_breakout", "BTC-PERP", json.dumps(STUDY)),
    )
    for t in tools:
        # Only "connect" is more than reading: it may start the app.
        assert t.annotations.read_only_hint == (t.name != "connect") and not t.annotations.destructive_hint
        needs = {"symbol": "DEMO-GOLD"} if "symbol" in t.input_schema.get("properties", {}) else {}
        if t.name == "get_candles":
            needs["timeframe"] = "15m"
        if t.name == "get_study":
            needs["study_id"] = 1
        result = await server.call_tool(t.name, needs)
        text = str(result)
        assert "curves" not in text and "mt5_login" not in text and '"error": "MarketMind is not' not in text, t.name
    rows = (await server.call_tool("get_indicators", {"symbol": "DEMO-GOLD"})).structured_content
    assert rows["many_years"][0] == "2009-03" and rows["rows"][0]["over_many_years"]["trades"] > 100
    assert "post" not in (SRC / "api/mcp_server.py").read_text().lower()


def test_claude_settings_file_is_kept_safe(tmp_path, monkeypatch):
    f = tmp_path / "claude_desktop_config.json"
    monkeypatch.setattr(claude_setup, "config_files", lambda: [f])
    f.write_text('{"theme": "dark", "mcpServers": {"other": {"command": "x"}}}')
    assert claude_setup.connect() == {"ok": True}
    data = json.loads(f.read_text())
    assert data["theme"] == "dark" and set(data["mcpServers"]) == {"other", "marketmind"}
    assert len(list(tmp_path.glob("*.backup-*"))) == 1 and claude_setup.status()["connected"]
    f.write_text("{broken")
    assert not claude_setup.connect()["ok"] and f.read_text() == "{broken"


FORBIDDEN = re.compile(r"order_send|order_check|positions_get|orders_get|/trade/|private|OK-ACCESS|api_key|apikey", re.I)

# Two words that are needed for reading, each in one file only. The next test pins what these files may ask for.
ONLY_READS = {"binance.py": ("APIKEY",), "mt5_readonly.py": ("positions_get",)}


def test_the_two_account_readers_ask_for_nothing_else():
    text = (SRC / "data/binance.py").read_text()
    paths = {m for m in re.findall(r'"(?:\{PRICES\})?(/[a-z]+/v\d/[^"]+)"', text)}
    assert paths == {
        "/api/v3/ticker/bookTicker", "/sapi/v1/account/apiRestrictions", "/api/v3/account", "/fapi/v3/positionRisk",
        "/fapi/v1/income",
    }  # fmt: skip
    calls = {n.attr for n in ast.walk(ast.parse(text)) if isinstance(n, ast.Attribute)}
    assert not calls & {"post", "put", "delete", "patch", "request", "stream", "send", "build_request"}
    assert text.count("X-MBX-APIKEY") == 1 == text.count("APIKEY")
    tree = ast.parse((SRC / "data/mt5_readonly.py").read_text())
    terminal = next(n for n in ast.walk(tree) if isinstance(n, ast.ClassDef) and n.name == "_Terminal")
    asked = {n.name for n in terminal.body if isinstance(n, ast.FunctionDef)}
    assert asked == {
        "initialize", "shutdown", "last_error", "account_info", "symbol_info", "symbol_info_tick", "symbols_get",
        "positions_get", "history_deals_get", "symbol_select", "copy_rates_from_pos",
    }  # fmt: skip


def test_no_order_code_exists():
    """Real orders must be impossible, not just switched off."""
    for path in SRC.rglob("*.py"):
        text = path.read_text()
        found = [m.group() for m in FORBIDDEN.finditer(text) if m.group() not in ONLY_READS.get(path.name, ())]
        assert not found, f"{path}: {found}"
        for node in ast.walk(ast.parse(text)):
            names = [a.name for a in node.names] if isinstance(node, ast.Import) else []
            names += [node.module or ""] if isinstance(node, ast.ImportFrom) else []
            assert not any(n.startswith("MetaTrader5") for n in names), path
        if path.name != "mt5_readonly.py":
            assert '"MetaTrader5"' not in text, path


def test_a_fresh_copy_has_every_file():
    """Bug 12: an ignore rule once hid a code folder, so only this computer had it."""
    import subprocess

    root = SRC.parent
    known = subprocess.run(
        ["git", "ls-files", "-co", "--exclude-standard", "marketmind"], cwd=root, capture_output=True, text=True
    )
    if known.returncode:
        pytest.skip("not a git copy")
    here = {p.relative_to(root).as_posix() for p in SRC.rglob("*") if p.is_file() and "__pycache__" not in p.parts}
    assert here == set(known.stdout.split())


def test_the_version_is_the_same_everywhere():
    """Bug 23: the app still called itself 2.0.0 after the package had become 3.0.0."""
    import tomllib

    from marketmind import __version__

    root = SRC.parent
    package = tomllib.loads((root / "pyproject.toml").read_text(encoding="utf-8"))["project"]["version"]
    screens = json.loads((root / "ui/web/package.json").read_text(encoding="utf-8"))["version"]
    assert __version__ == package == screens


def test_a_study_is_only_shown_on_the_market_it_tested(tmp_path):
    e = Engine(tmp_path, online=False)
    rows = [
        ("XAU-PERP", "XAU-PERP", "A"),  # the OKX contract with its own costs
        ("XAU-PERP", "XAUUSD", "B"),  # gold history with the broker's costs
        ("BTC-PERP", "XAUUSD", "C"),  # Bitcoin history with gold costs fits no market
        ("ETH-PERP", "ETH-PERP", "D"),
    ]
    for data, costs, verdict in rows:
        e.db.execute(
            "INSERT INTO research(ts, symbol, strategy, timeframe, cost_profile, fingerprint, body) "
            "VALUES (1,?,'s','1h',?,'f',?)",
            (data, costs, json.dumps({"verdict": verdict})),
        )
    assert views._latest_verdicts(e) == {"XAU-PERP|s|1h": "A", "XAUUSD|s|1h": "B", "ETH-PERP|s|1h": "D"}
