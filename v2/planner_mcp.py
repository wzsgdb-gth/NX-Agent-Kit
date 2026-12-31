"""Optional stdio transport for V2 planners and metric snapshots."""
import json

from mcp import types
from mcp.server import Server
from mcp.server.stdio import stdio_server


async def plans(schemas, handler):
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


async def snapshot(schema, root, part, sha256, capture, query):
    server = Server("nxak-part-measure")
    row, identity, report = capture(root, part, sha256)

    @server.list_tools()
    async def listing():
        return [types.Tool(**schema)]

    @server.call_tool()
    async def call(name, arguments):
        if name != "nx_measure":
            raise ValueError("unknown tool")
        data = query(part, identity, report, arguments)
        return types.CallToolResult(
            content=[types.TextContent(type="text", text=json.dumps(data, allow_nan=False))],
            structuredContent=data,
            _meta={"nxak/sha256": identity[-1], "nxak/units": "mm", "nxak/version": row["version"]})

    async with stdio_server() as (reader, writer):
        await server.run(reader, writer, server.create_initialization_options())
