"""V1-compatible read-only planning. Optional MCP transport, no NX session."""
import argparse
import asyncio
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
TOOLS = HERE.parent / "tools" / "preview7"
sys.path[:0] = [str(HERE), str(TOOLS)]
import roller_adapter
import sorting_adapter

CALLS = {"nx_roller_conveyor_plan": roller_adapter.call, "nx_sorting_cycle_plan": sorting_adapter.call}


def unique(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("duplicate field")
    return result


def catalog(only=None):
    selected = set(only) if only is not None else set(CALLS)
    if not selected or not selected <= CALLS.keys():
        raise ValueError("unknown planner")
    schemas = {}
    for name, stem in zip(CALLS, ("roller", "sorting"), strict=True):
        if name in selected:
            data = json.loads((TOOLS / (stem + ".json")).read_bytes(), object_pairs_hook=unique)
            if data["name"] != name:
                raise ValueError("schema mismatch")
            schemas[name] = data
    return schemas


def invoke(name, arguments):
    if name not in CALLS:
        raise ValueError("unknown planner")
    return "v2", CALLS[name](arguments)


async def serve(only=None, *, handler=invoke):
    from mcp import types
    from mcp.server import Server
    from mcp.server.stdio import stdio_server

    schemas = catalog(only)
    server = Server("nxak-compatible-planners")

    @server.list_tools()
    async def listing():
        return [types.Tool(**schema) for schema in schemas.values()]

    @server.call_tool()
    async def call(name, arguments):
        if name not in schemas:
            raise ValueError("planner is not enabled")
        engine, reply = handler(name, arguments)
        payload = reply["result"] if reply["ok"] else reply["error"]
        return types.CallToolResult(
            content=[types.TextContent(type="text", text=json.dumps(payload, allow_nan=False))],
            structuredContent=payload if reply["ok"] else None, isError=not reply["ok"],
            _meta={"nxak/engine": engine})

    async with stdio_server() as (reader, writer):
        await server.run(reader, writer, server.create_initialization_options())


def main():
    cli = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    commands = cli.add_subparsers(dest="action", required=True)
    commands.add_parser("list")
    call = commands.add_parser("call", allow_abbrev=False)
    call.add_argument("name", choices=CALLS)
    call.add_argument("--arguments", default="{}", help="JSON object, or - for stdin")
    service = commands.add_parser("serve", allow_abbrev=False)
    service.add_argument("--only", choices=CALLS, action="append")
    args = cli.parse_args()
    if args.action == "serve":
        asyncio.run(serve(args.only))
        return 0
    if args.action == "list":
        print(json.dumps(list(catalog().values()), allow_nan=False))
        return 0
    try:
        raw = sys.stdin.buffer.read(16385) if args.arguments == "-" else args.arguments.encode()
        if len(raw) > 16384:
            raise ValueError()
        arguments = json.loads(raw.decode("utf-8-sig"), object_pairs_hook=unique)
        engine, reply = invoke(args.name, arguments)
        print(json.dumps(dict(reply, engine=engine), allow_nan=False))
        return 0 if reply["ok"] else 2
    except (TypeError, ValueError, RecursionError, OverflowError):
        print(json.dumps(dict(ok=False, error=dict(code="NX_INVALID_ARGUMENT", message="Check request JSON."))))
        return 2


if __name__ == "__main__":
    sys.exit(main())
