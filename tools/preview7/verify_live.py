"""Exercise real MCP stdio against an isolated temporary routing store."""
import argparse
import asyncio
from datetime import timedelta
import json
from pathlib import Path
import sys
import tempfile

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import route


async def run(store):
    args = ["-I", "-B", str(HERE / "roller_mcp.py")]
    if store:
        route.initialize(store)
        args += ["--store", str(store)]
    params = StdioServerParameters(command=sys.executable, args=args)
    async with stdio_client(params) as (reader, writer):
        async with ClientSession(reader, writer, read_timeout_seconds=timedelta(seconds=30)) as client:
            await client.initialize()
            tools = (await client.list_tools()).tools
            if len(tools) != 1 or tools[0].model_dump(exclude_none=True, by_alias=True) != route.SCHEMA:
                raise ValueError("unexpected tool declaration")
            for request in [{}, {"surface_speed_mm_s": -250, "transmission": "crossed_belt",
                                 "sample_count": 1000}, {"transmission": "direct"}]:
                result = await client.call_tool(route.NAME, request)
                if not result.meta or result.meta.get("nxak/engine") != "v2":
                    raise ValueError("unexpected route")
                reply = ({"ok": False, "error": json.loads(result.content[0].text)} if result.isError
                         else {"ok": True, "result": result.structuredContent})
                route.parity.compare(request, route.invoke(store, request)[1], reply)
            if not (await client.call_tool(route.NAME, {"sample_count": 1})).isError:
                raise ValueError("invalid sample count accepted")
            print("PASS V2 offline and stdio results")
            if not (await client.call_tool(route.NAME, {"surface_speed_mm_s": True})).isError:
                raise ValueError("schema bypass")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--store", action="store_true")
    if parser.parse_args().store:
        with tempfile.TemporaryDirectory() as folder:
            asyncio.run(run(Path(folder).resolve()))
    else:
        asyncio.run(run(None))
