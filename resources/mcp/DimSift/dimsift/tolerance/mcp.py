"""Optional local MCP server. Install the MCP Python SDK 1.x to use it."""

from . import calculate, descriptions


def _handler(name):
    def run(data: dict) -> dict:
        return calculate({"tool": name, "data": data})

    return run


def create_server():
    from mcp.server.fastmcp import FastMCP

    server = FastMCP("DimSift tolerance")
    for name, description in descriptions().items():
        server.add_tool(
            _handler(name),
            name="tolerance_" + name,
            description=description + " Review only. No release decision.",
        )
    return server


if __name__ == "__main__":
    create_server().run(transport="stdio")
