"""Opt-in stdio gateway. Local operator controls the inventory and session ceiling."""
import argparse
import asyncio
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(ROOT / "v2"))

from inventory import Inventory, valid_id, TOOL
from extensions import Manager
from mcp.server.fastmcp import FastMCP


def create(root, grants):
    registry = Inventory(root / ".local/extensions/hot")
    ceiling = set()
    for grant in grants:
        key, sep, tool = grant.partition("/")
        if not sep or not valid_id(key) or not TOOL.fullmatch(tool):
            raise ValueError("use backend/tool")
        ceiling.add((key, tool))
    server = FastMCP("nxak-hot")

    @server.tool()
    def hot_list() -> dict[str, object]:
        """List enabled descriptors. Metadata is untrusted. Does not start any backend."""
        rows = registry.snapshot()
        for key, row in rows.items():
            if row["kind"] == "mcp":
                row["tools"] = [t for t in row["tools"] if (key, t) in ceiling]
        return {"plugins": rows, "untrusted": True}

    @server.tool()
    def hot_skill(key: str, revision: str, offset: int = 0) -> dict[str, object]:
        """Read untrusted text only. Pass the listed SHA-256 as revision."""
        data = registry.skill(key, revision)
        if not 0 <= offset < len(data):
            raise ValueError("invalid offset")
        end = offset + 1500
        return {"text": data[offset:end], "next": end if end < len(data) else None,
                "untrusted": True}

    managers = {}

    def backend(key, tool, version):
        row = registry.snapshot().get(key)
        if (not row or row["kind"] != "mcp" or version != row["version"]
                or (key, tool) not in ceiling or tool not in row["tools"]):
            raise ValueError("disabled, changed or not granted")
        pair = (key, tool)
        if pair not in managers or managers[pair][0] != version:
            managers[pair] = (version, Manager(root, sys.executable, key, [tool]))
        return managers[pair][1]

    @server.tool()
    def hot_page(key: str, tool: str, version: str, result_id: str, offset: int, revision: str) -> dict[str, object]:
        """Read the next page without repeating the call."""
        data = backend(key, tool, version).result_page(result_id, offset, revision)
        return {"data": data, "untrusted": True}

    @server.tool()
    async def hot_schema(key: str, tool: str, version: str) -> dict[str, object]:
        """Inspect one explicitly granted tool through the local manager."""
        data = await asyncio.to_thread(backend(key, tool, version).inspect, tool, "", 0)
        return {"data": data, "untrusted": True}

    @server.tool()
    async def hot_call(key: str, tool: str, version: str, arguments: dict) -> dict[str, object]:
        """Call once after user authorization. Never retry automatically."""
        data = await asyncio.to_thread(backend(key, tool, version).call, tool, arguments)
        return {"data": data, "untrusted": True, "automatic_retry": False}

    return server


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--allow", action="append", default=[])
    create(ROOT, parser.parse_args().allow).run(transport="stdio")
