"""Optional, single-snapshot nx_measure endpoint. No path or write commands."""
import argparse
import asyncio
import json
from pathlib import Path
import sys

from mcp import types
from mcp.server import Server
from mcp.server.stdio import stdio_server

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import measure_part as mp

SCHEMA = json.loads((HERE / "measure.json").read_bytes())
SCHEMA["description"] = (
    "测量启动时指定的毫米零件快照。首次省略 tags，随后仅使用本会话返回的 tag。"
    "体积 mm³、表面积 mm²、NX 质量 kg、面数及边数。多体逐项合计，重叠会重复计算。"
)


async def serve(root, part):
    identity, report = mp.capture(root, part)
    server = Server("nxak-solid-snapshot")

    @server.list_tools()
    async def listing():
        return [types.Tool(**SCHEMA)]

    @server.call_tool()
    async def invoke(name, arguments):
        if name != SCHEMA["name"]:
            raise ValueError("unknown tool")
        try:
            if mp._snapshot(part) != identity:
                raise ValueError("stale part")
        except (OSError, ValueError, RuntimeError):
            raise ValueError("source changed or unavailable, restart snapshot") from None
        data = mp.select(report, arguments)
        return types.CallToolResult(
            content=[types.TextContent(type="text", text=json.dumps(data, allow_nan=False))],
            structuredContent=data, _meta={"nxak/sha256": identity[-1], "nxak/units": "mm"})

    async with stdio_server() as (reader, writer):
        await server.run(reader, writer, server.create_initialization_options())


if __name__ == "__main__":
    parser = argparse.ArgumentParser(allow_abbrev=False)
    parser.add_argument("--root", required=True, type=Path)
    parser.add_argument("--part", required=True, type=Path)
    args = parser.parse_args()
    asyncio.run(serve(args.root, args.part))
