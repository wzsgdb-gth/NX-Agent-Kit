"""Live two-cylinder MCP test. Operates on a private copy of a trusted fixture."""
import argparse
import asyncio
from datetime import timedelta
import json
import math
from pathlib import Path
import shutil
import sys
import tempfile

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import measure_part as mp


def require(ok):
    if not ok:
        raise RuntimeError("unexpected measurement response")


async def run(root, fixture):
    before = mp._snapshot(fixture)
    with tempfile.TemporaryDirectory() as tmp:
        source = Path(tmp).resolve() / "input.prt"
        shutil.copyfile(fixture, source)
        args = ["-I", "-B", str(HERE / "solid_mcp.py"), "--root", str(root), "--part", str(source)]
        params = StdioServerParameters(command=sys.executable, args=args)
        async with stdio_client(params) as (reader, writer):
            async with ClientSession(reader, writer, read_timeout_seconds=timedelta(seconds=150)) as client:
                await client.initialize()
                tools = (await client.list_tools()).tools
                schema = json.loads((HERE / "measure.json").read_bytes())
                require(len(tools) == 1 and tools[0].name == "nx_measure"
                        and tools[0].inputSchema == schema["inputSchema"]
                        and tools[0].outputSchema == schema["outputSchema"])

                async def query(arguments):
                    response = await client.call_tool("nx_measure", arguments)
                    require(not response.isError and response.meta["nxak/sha256"] == before[-1])
                    return response.structuredContent

                result = await query({})
                require(result["count"] == 2)
                rows = result["bodies"]
                for row, radius in zip(sorted(rows, key=lambda b: b["volume_mm3"]), (5, 10), strict=True):
                    require(abs(row["volume_mm3"] - math.pi * radius**2 * 10) <= 0.00051)
                    require(abs(row["area_mm2"] - 2 * math.pi * radius * (radius + 10)) <= 0.00051)
                    require((row["faces"], row["edges"]) == (3, 2))
                require(abs(result["total"]["volume_mm3"] - 1250*math.pi) <= 0.001)
                tags = [r["tag"] for r in rows]
                require((await query({"tags": tags[::-1]}))["bodies"] == rows[::-1])
                require(await query({"tags": tags[:1]}) == {"count": 1, "bodies": rows[:1]})
                for bad in ({"tags": ["missing"]}, {"tags": tags * 2}, {"part": "other.prt"}):
                    require((await client.call_tool("nx_measure", bad)).isError)
                require(await query({"tags": None}) == result)
                source.rename(source.with_suffix(".moved"))
                require((await client.call_tool("nx_measure", {})).isError)
                print("PASS schema, two solids, analytical geometry, selection, errors, stale snapshot")
    require(mp._snapshot(fixture) == before)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--fixture", type=Path, required=True)
    args = parser.parse_args()
    asyncio.run(run(args.root, args.fixture))
