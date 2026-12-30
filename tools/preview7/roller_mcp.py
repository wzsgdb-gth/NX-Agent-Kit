"""Optional single-tool stdio endpoint. Never exposes route administration."""
import argparse
import asyncio
import json
from pathlib import Path
import sys

from mcp import types
from mcp.server import Server
from mcp.server.stdio import stdio_server

sys.path.insert(0, str(Path(__file__).resolve().parent))
import route


async def serve(store, allow_v1):
    server = Server("nxak-roller")
    pinned = {"v2": route.digest("v2")}
    if allow_v1:
        pinned["v1"] = route.digest("v1")

    @server.list_tools()
    async def listing():
        return [types.Tool(**route.SCHEMA)]

    @server.call_tool()
    async def invoke(name, arguments):
        if name != route.NAME:
            raise ValueError("unknown tool")
        try:
            engine, reply = route.invoke(store, arguments, allow_v1, pinned=pinned)
        except Exception:
            raise ValueError("route unavailable, inspect local configuration") from None
        data = reply["result"] if reply["ok"] else reply["error"]
        text = json.dumps(data, allow_nan=False)
        return types.CallToolResult(
            content=[types.TextContent(type="text", text=text)],
            structuredContent=data if reply["ok"] else None,
            isError=not reply["ok"], _meta={"nxak/engine": engine})

    async with stdio_server() as (reader, writer):
        await server.run(reader, writer, server.create_initialization_options())


if __name__ == "__main__":
    parser = argparse.ArgumentParser(allow_abbrev=False)
    parser.add_argument("--store", type=Path)
    parser.add_argument("--allow-v1", action="store_true")
    args = parser.parse_args()
    if args.allow_v1 and args.store is None:
        parser.error("legacy access requires explicit store")
    asyncio.run(serve(args.store, args.allow_v1))
