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


async def serve(store):
    server = Server("nxak-roller")
    pinned = {"v2": route.digest("v2")}

    @server.list_tools()
    async def listing():
        return [types.Tool(**route.SCHEMA)]

    @server.call_tool()
    async def invoke(name, arguments):
        if name != route.NAME:
            raise ValueError("unknown tool")
        try:
            engine, reply = route.invoke(store, arguments, pinned=pinned)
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
    args = parser.parse_args()
    asyncio.run(serve(args.store))
