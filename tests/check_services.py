"""Check both locally generated MCP entries without opening NX."""
import asyncio
import json
import sys
from pathlib import Path

from mcp import ClientSession, StdioServerParameters, stdio_client


async def check(entry, expected):
    params = StdioServerParameters(
        command=entry["command"], args=entry["args"], env=entry["env"]
    )
    async with stdio_client(params) as (reader, writer):
        async with ClientSession(reader, writer) as session:
            await session.initialize()
            listing = await session.list_tools()
            if expected not in {tool.name for tool in listing.tools}:
                raise RuntimeError(f"Missing tool {expected}")
            return len(listing.tools)


async def main(path):
    servers = Path(path).read_text(encoding="utf-8-sig")
    entries = json.loads(servers)["mcpServers"]
    failed = False
    for name, tool in (("nx_api", "dev_environment"), ("nx_runtime", "nx_status")):
        try:
            count = await asyncio.wait_for(check(entries[name], tool), timeout=60)
            print(f"PASS {name}: {count} tools, including {tool}")
        except Exception as error:
            failed = True
            print(f"FAIL {name}: {error!r}", file=sys.stderr)
    return int(failed)


if __name__ == "__main__":
    sys.exit(asyncio.run(main(sys.argv[1])))
