"""Developer-only live migration rehearsal. Never include in V2 distribution."""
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
ROLLER = "nx_roller_conveyor_plan"
SORTING = "nx_sorting_cycle_plan"
REQUESTS = [(SORTING, {}), (SORTING, {"gap_mm": 160}), (SORTING, {"package_count": 0}),
            (ROLLER, {}), (ROLLER, {"surface_speed_mm_s": -100}), (ROLLER, {"sample_count": 1})]


async def host(args):
    sys.path[:0] = [str(args.package / "v2"), str(HERE)]
    import planners
    import verify_planners

    def route(name, arguments):
        enabled = json.loads(args.state.read_bytes())
        if not isinstance(enabled, list) or not set(enabled) <= {ROLLER, SORTING}:
            raise ValueError("invalid rehearsal route")
        if name in enabled:
            return planners.invoke(name, arguments)
        return "v1", verify_planners.legacy_call(args.legacy, name, arguments)

    await planners.serve(handler=route)


async def check(args, folder):
    state = folder / "v2.json"
    params = StdioServerParameters(command=sys.executable, args=[
        "-I", "-B", str(Path(__file__).resolve()), "--package", str(args.package),
        "--legacy", str(args.legacy), "--state", str(state)], cwd=str(folder))
    async with stdio_client(params) as (reader, writer):
        async with ClientSession(reader, writer, read_timeout_seconds=timedelta(seconds=30)) as client:
            await client.initialize()
            if {item.name for item in (await client.list_tools()).tools} != {ROLLER, SORTING}:
                raise ValueError("wrong tools")
            baseline = []
            for selection in ([], [SORTING], [SORTING, ROLLER], [ROLLER], []):
                staged = folder / "next.json"
                staged.write_bytes(json.dumps(selection).encode())
                os.replace(staged, state)
                wave = []
                for name, fields in REQUESTS:
                    reply = await client.call_tool(name, fields)
                    engine = "v2" if name in selection else "v1"
                    if not reply.meta or reply.meta.get("nxak/engine") != engine:
                        raise ValueError("route not changed")
                    invalid = fields.get("sample_count") == 1 or fields.get("package_count") == 0
                    if reply.isError != invalid:
                        raise ValueError("error semantics changed")
                    wave.append((reply.isError, reply.structuredContent, json.loads(reply.content[0].text)))
                if baseline and wave != baseline:
                    raise ValueError("changed reply")
                baseline = wave
                print("PASS", len(wave), "V2 tools", selection)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(allow_abbrev=False)
    cli.add_argument("--legacy", required=True, type=Path)
    cli.add_argument("--package", required=True, type=Path)
    cli.add_argument("--state", type=Path)
    args = cli.parse_args()
    args.legacy = args.legacy.resolve(strict=True)
    args.package = args.package.resolve(strict=True)
    if args.state:
        asyncio.run(host(args))
    else:
        with tempfile.TemporaryDirectory() as temp:
            asyncio.run(check(args, Path(temp).resolve()))
