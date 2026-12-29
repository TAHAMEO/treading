"""Talks to MarketMind the way Claude does: says connect, waits for the app to start, and reads every tool once."""

import asyncio
import json
import sys

from mcp.client.session import ClientSession
from mcp.client.stdio import StdioServerParameters, get_default_environment, stdio_client


async def main() -> None:
    env = {**get_default_environment(), **dict(x.split("=", 1) for x in sys.argv[1:])}
    server = StdioServerParameters(command=sys.executable, args=["-m", "marketmind", "mcp"], env=env)
    async with stdio_client(server) as (r, w), ClientSession(r, w) as claude:
        await claude.initialize()
        first = json.loads((await claude.call_tool("connect", {})).content[0].text)
        assert first["connected"], first
        prices = len(first["live_prices"])
        tools = [t for t in (await claude.list_tools()).tools if t.name not in ("connect", "get_study")]
        bad = []
        for t in tools:
            needs = {"symbol": "DEMO-GOLD"} if "symbol" in t.input_schema.get("properties", {}) else {}
            if t.name == "get_candles":
                needs["timeframe"] = "4h"
            answer = await claude.call_tool(t.name, needs)
            if answer.is_error or '"error":"MarketMind' in answer.content[0].text.replace(": ", ":"):
                bad.append(t.name)
        assert not bad, bad
    print(f"Claude connected, app started by it: {first['started_now']}, {prices} live prices, {len(tools)} tools answered")


asyncio.run(main())
