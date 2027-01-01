"""Local web server. It listens on this computer only and refuses requests that come from other websites."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from decimal import Decimal
from pathlib import Path
from typing import Annotated, Any, Literal

import keyring.errors
from fastapi import FastAPI, HTTPException, Query, Request, Response, WebSocket, WebSocketDisconnect
from fastapi import Path as PathParam
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from marketmind import __version__
from marketmind.api import claude_setup, desk_views, views
from marketmind.core.instruments import INSTRUMENTS
from marketmind.data import binance
from marketmind.engine.app import Engine
from marketmind.engine.commands import Commands
from marketmind.features.indicators import INDICATORS
from marketmind.ledger.ledger import LedgerName

WEB = Path(__file__).resolve().parent.parent / "web"
RiskShare = Annotated[Decimal, Query(gt=0, le=2, allow_inf_nan=False)]
Timeframe = Literal["1m", "5m", "10m", "15m", "30m", "1h", "2h", "3h", "4h", "1d"]
SymbolParam = Annotated[str, PathParam(pattern="^(" + "|".join(INSTRUMENTS) + ")$")]
SymbolQuery = Annotated[str, Query(pattern="^(" + "|".join(INSTRUMENTS) + ")$")]
Amount = Annotated[Decimal, Query(gt=0, le=Decimal("1e12"), allow_inf_nan=False)]
CSP = (
    "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; "
    "connect-src 'self' ws://127.0.0.1:* ws://localhost:*; frame-ancestors 'none'; base-uri 'none'; form-action 'none'"
)


class CommandBody(BaseModel):
    id: str = Field(min_length=8, max_length=64, pattern=r"^[A-Za-z0-9-]+$")
    type: str = Field(max_length=40)
    payload: dict[str, Any] = Field(default_factory=dict)


class PasswordBody(BaseModel):
    login: int = Field(ge=1, le=2**53)
    password: str = Field(min_length=1, max_length=200, repr=False)


class KeyBody(BaseModel):
    key: str = Field(pattern=r"^[A-Za-z0-9]{16,128}$", repr=False)
    secret: str = Field(pattern=r"^[A-Za-z0-9]{16,128}$", repr=False)


BIGGEST_FILE = 20_000_000


def is_local(host: str | None) -> bool:
    return (host or "").rsplit(":", 1)[0] in ("127.0.0.1", "localhost")


def origin_ok(origin: str | None, host: str | None) -> bool:
    return origin is None or origin == f"http://{host}"


def create_app(engine: Engine) -> FastAPI:
    commands = Commands(engine)

    @asynccontextmanager
    async def life(_: FastAPI) -> AsyncIterator[None]:
        await engine.start()
        yield
        await engine.stop()

    app = FastAPI(title="MarketMind", version=__version__, lifespan=life, docs_url=None, redoc_url=None)

    @app.middleware("http")
    async def guard(request: Request, call: Callable[[Request], Awaitable[Response]]) -> Response:
        host = request.headers.get("host")
        if not is_local(host) or not origin_ok(request.headers.get("origin"), host):
            return JSONResponse({"detail": "Only this computer may use MarketMind."}, 403)
        if request.method not in ("GET", "HEAD") and request.headers.get("x-marketmind") != "1":
            return JSONResponse({"detail": "Missing app header."}, 403)
        response = await call(request)
        response.headers["Content-Security-Policy"] = CSP
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "no-referrer"
        if request.url.path.startswith("/api/"):
            response.headers["Cache-Control"] = "no-store"
        return response

    @app.get("/api/overview")
    async def overview() -> dict[str, Any]:
        return views.overview(engine)

    @app.get("/api/chart/{symbol}/{timeframe}")
    async def chart(symbol: SymbolParam, timeframe: Timeframe) -> dict[str, Any]:
        return views.chart(engine, symbol, timeframe)

    @app.get("/api/plan/{symbol}/{timeframe}")
    async def plan(symbol: SymbolParam, timeframe: Timeframe) -> dict[str, Any]:
        return views.plan(engine, symbol, timeframe)

    @app.get("/api/indicators/{symbol}/{timeframe}")
    async def indicators(symbol: SymbolParam, timeframe: Timeframe) -> dict[str, Any]:
        return views.indicators(engine, symbol, timeframe)

    @app.get("/api/indicator-lines/{symbol}/{timeframe}/{indicator}")
    async def indicator_lines(symbol: SymbolParam, timeframe: Timeframe, indicator: str) -> dict[str, Any]:
        if indicator not in INDICATORS:
            raise HTTPException(404, "There is no such indicator.")
        return views.indicator_lines(engine, symbol, timeframe, indicator)

    @app.get("/api/frames/{symbol}")
    async def frames(symbol: SymbolParam) -> dict[str, Any]:
        return views.frames(engine, symbol)

    @app.get("/api/expect/{idea}")
    async def expect(idea: Literal["smart_breakout", "trend_follow", "high_win_rate"], risk_pct: RiskShare) -> dict[str, Any]:
        return await asyncio.to_thread(views.expect, idea, risk_pct)

    @app.get("/api/flow/{symbol}/{timeframe}")
    async def flow(symbol: SymbolParam, timeframe: Literal["1m", "5m", "15m"]) -> dict[str, Any]:
        return views.flow(engine, symbol, timeframe)

    @app.get("/api/heat/{symbol}")
    async def heat(symbol: SymbolParam) -> dict[str, Any]:
        return views.heat(engine, symbol)

    @app.get("/api/live/{symbol}")
    async def live(symbol: SymbolParam) -> dict[str, Any]:
        return views.live(engine, symbol, -1)

    @app.get("/api/evidence/{symbol}/{timeframe}")
    async def evidence(symbol: SymbolParam, timeframe: Timeframe) -> dict[str, Any]:
        return views.evidence(engine, symbol, timeframe)

    @app.get("/api/setups")
    async def setups() -> dict[str, Any]:
        return views.setups(engine)

    @app.get("/api/paper/{ledger}")
    async def paper(ledger: Literal["PAPER", "PRACTICE"]) -> dict[str, Any]:
        return views.paper(engine, LedgerName(ledger))

    @app.get("/api/records")
    async def records() -> dict[str, Any]:
        return views.records(engine)

    @app.get("/api/research")
    async def research() -> dict[str, Any]:
        return views.research(engine)

    @app.get("/api/history-check/{symbol}")
    async def history_check(symbol: SymbolParam) -> dict[str, Any]:
        return await asyncio.to_thread(views.history_check, engine, symbol)

    @app.get("/api/study/{study_id}")
    async def study(study_id: Annotated[int, PathParam(ge=1, le=2**53)]) -> dict[str, Any]:
        try:
            return views.study(engine, study_id)
        except LookupError as error:
            raise HTTPException(404, str(error)) from None

    @app.get("/api/large-traders")
    async def large_traders() -> dict[str, Any]:
        return views.large_traders(engine)

    @app.get("/api/news")
    async def news() -> dict[str, Any]:
        return desk_views.news(engine)

    @app.get("/api/prediction/{symbol}")
    async def prediction(symbol: SymbolParam) -> dict[str, Any]:
        return desk_views.prediction(engine, symbol)

    @app.get("/api/risk/{ledger}")
    async def risk(ledger: Literal["PAPER", "PRACTICE"]) -> dict[str, Any]:
        return desk_views.risk(engine, LedgerName(ledger))

    @app.get("/api/connections")
    async def connections() -> dict[str, Any]:
        return desk_views.connections(engine)

    @app.get("/api/journal")
    async def journal() -> dict[str, Any]:
        return desk_views.journal(engine)

    @app.post("/api/journal")
    async def import_trades(request: Request) -> dict[str, Any]:
        """The body is the file itself. It is read on this computer and not kept."""
        body = bytearray()
        async for part in request.stream():
            body += part
            if len(body) > BIGGEST_FILE:
                return {"ok": False, "error": "This file is too big. Export a shorter period."}
        try:
            return {"ok": True, **engine.import_trades(bytes(body))}
        except ValueError as error:
            return {"ok": False, "error": str(error)}

    @app.post("/api/binance-key")
    async def binance_key(body: KeyBody) -> dict[str, Any]:
        """Goes straight to the computer's own password store, and is checked against Binance right after."""
        try:
            await asyncio.to_thread(binance.save_key, body.key, body.secret)
        except keyring.errors.KeyringError:
            return {"ok": False, "error": "This computer has no password store that the app can use."}
        engine.desk.look_again()
        return {"ok": True}

    @app.post("/api/binance-key/forget")
    async def forget_binance_key() -> dict[str, Any]:
        try:
            await asyncio.to_thread(binance.forget_key)
        except keyring.errors.KeyringError:
            return {"ok": False, "error": "The key could not be removed from this computer's password store."}
        engine.desk.look_again()
        return {"ok": True}

    @app.get("/api/diagnostics")
    async def diagnostics() -> dict[str, Any]:
        return views.diagnostics(engine)

    @app.get("/api/calculator")
    async def calculator(
        symbol: SymbolQuery, equity: Amount, entry: Amount, stop: Amount,
        risk_pct: RiskShare,
    ) -> dict[str, Any]:  # fmt: skip
        return views.calculator(engine, symbol, equity, risk_pct, entry, stop)

    @app.get("/api/export/{kind}.csv")
    async def export(kind: Literal["trades", "records"]) -> Response:
        headers = {"Content-Disposition": f'attachment; filename="marketmind-{kind}.csv"'}
        return Response("\ufeff" + views.export_csv(engine, kind), media_type="text/csv", headers=headers)

    @app.get("/api/debug-bundle")
    async def bundle() -> Response:
        headers = {"Content-Disposition": 'attachment; filename="marketmind-help.zip"'}
        return Response(views.debug_bundle(engine), media_type="application/zip", headers=headers)

    @app.get("/api/claude")
    async def claude() -> dict[str, Any]:
        return claude_setup.status()

    @app.post("/api/claude")
    async def connect_claude() -> dict[str, Any]:
        return claude_setup.connect()

    @app.post("/api/commands")
    async def command(body: CommandBody) -> dict[str, Any]:
        return commands.run(body.id, body.type, body.payload)

    @app.post("/api/mt5-password")
    async def mt5_password(body: PasswordBody) -> dict[str, Any]:
        """Goes straight to the computer's own password store. It is never logged or kept in the database."""
        try:
            await asyncio.to_thread(engine.save_mt5_password, body.login, body.password)
        except keyring.errors.KeyringError:
            return {"ok": False, "error": "This computer has no password store that the app can use."}
        return {"ok": True}

    @app.websocket("/ws/{symbol}")
    async def socket(ws: WebSocket, symbol: str) -> None:
        host = ws.headers.get("host")
        if not is_local(host) or not origin_ok(ws.headers.get("origin"), host) or symbol not in INSTRUMENTS:
            await ws.close(1008)
            return
        await ws.accept()

        async def send() -> None:
            last = -1
            while True:
                data = views.live(engine, symbol, last)
                if data["trades"]:
                    last = data["trades"][-1][0]
                await ws.send_json(data)
                await asyncio.sleep(0.25)

        async def listen() -> None:
            while True:
                await ws.receive_text()

        tasks = [asyncio.create_task(send()), asyncio.create_task(listen())]
        try:
            done, _ = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
            for t in done:
                error = t.exception()
                if error and not isinstance(error, WebSocketDisconnect | RuntimeError):
                    raise error
        finally:
            for t in tasks:
                t.cancel()

    @app.api_route("/api/{rest:path}", methods=["GET", "POST"], include_in_schema=False)
    async def missing(rest: str) -> Response:
        raise HTTPException(404, "Not found")

    if WEB.exists():
        app.mount("/", StaticFiles(directory=WEB, html=True), name="web")
    return app
