"""Exercise real MCP stdio against an isolated temporary routing store."""
import argparse
import asyncio
from datetime import timedelta
import json
import os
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
    env = {}
    if store:
        route.change(store, "init-v1")
        args += ["--store", str(store), "--allow-v1"]
        if "NXAK_V1_ROOT" in os.environ:
            env["NXAK_V1_ROOT"] = os.environ["NXAK_V1_ROOT"]
    params = StdioServerParameters(command=sys.executable, args=args, env=env)
    async with stdio_client(params) as (reader, writer):
        async with ClientSession(reader, writer, read_timeout_seconds=timedelta(seconds=30)) as client:
            await client.initialize()
            tools = (await client.list_tools()).tools
            if len(tools) != 1 or tools[0].model_dump(exclude_none=True, by_alias=True) != route.SCHEMA:
                raise ValueError("unexpected tool declaration")
            baseline = []
            for step in (["v1", "v2", "v1"] if store else ["v2"]):
                if store and baseline:
                    status = route.change(store, "switch-v2" if step == "v2" else "rollback")
                    print("admin", status)
                results = []
                for request in [{}, {"surface_speed_mm_s": -250, "transmission": "crossed_belt",
                                     "sample_count": 1000}, {"transmission": "direct"},
                                {"sample_count": 1}]:
                    result = await client.call_tool(route.NAME, request)
                    if not result.meta or result.meta.get("nxak/engine") != step:
                        raise ValueError("unexpected route")
                    reply = ({"ok": False, "error": json.loads(result.content[0].text)} if result.isError
                             else {"ok": True, "result": result.structuredContent})
                    route.parity.compare(request, reply, reply)
                    results.append(reply)
                if baseline and results != baseline:
                    raise ValueError("wire output drift")
                baseline = results
                print("PASS", step, len(results))
            if not (await client.call_tool(route.NAME, {"surface_speed_mm_s": True})).isError:
                raise ValueError("schema bypass")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--migration", action="store_true")
    if parser.parse_args().migration:
        with tempfile.TemporaryDirectory() as folder:
            asyncio.run(run(Path(folder).resolve()))
    else:
        asyncio.run(run(None))
