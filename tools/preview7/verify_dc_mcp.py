"""MCP handshake against a locally verified optional Siemens package. No modeling calls."""
import argparse
import asyncio
import json
import os
from pathlib import Path
import re
import sys
from tempfile import TemporaryDirectory

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client


async def menu(client):
    listing = {}
    cursor = None
    for _ in range(16):
        page = await client.list_tools(cursor=cursor)
        for tool in page.tools:
            if tool.name in listing or len(listing) >= 1024:
                raise ValueError("unexpected menu")
            listing[tool.name] = sorted(tool.inputSchema.get("properties", {}))
        cursor = page.nextCursor
        if not cursor:
            return listing
    raise ValueError("incomplete menu")


async def inspect(package, root, status):
    code = package.resolve(strict=True) / "v2"
    sys.path.insert(0, str(code))
    import dc_mcp
    if Path(dc_mcp.__file__).resolve() != code / "dc_mcp.py":
        raise ValueError("mixed modules")
    with TemporaryDirectory(prefix="nxak-dc-") as job:
        folder = Path(job).resolve()
        config = dc_mcp.config(root, folder, enable=True)
        name, = config["mcpServers"]
        entry = config["mcpServers"][name]
        Path(entry["env"]["DC_LOG_FILE_PATH"]).mkdir(parents=True)
        dc_mcp.validate(root, folder, config, enable=True)
        env = dict(entry["env"], TEMP=str(folder), TMP=str(folder))
        launch = StdioServerParameters(command=entry["command"], args=entry["args"], env=env, cwd=folder)
        with open(os.devnull, "w") as quiet:
            async with asyncio.timeout(60), stdio_client(launch, errlog=quiet) as streams:
                async with ClientSession(*streams) as client:
                    init = await client.initialize()
                    if init.capabilities.tools is None or init.serverInfo.name.casefold() != "designcenter":
                        raise RuntimeError("unexpected MCP service")
                    listing = await menu(client)
                    result = dict(name=init.serverInfo.name, version=init.serverInfo.version,
                                  protocol=init.protocolVersion, server_id=name, tools=listing,
                                  tool_calls=0, modeling_calls=0, session_binding_verified=False)
                    if status and listing.get("dc_connection_status") == []:
                        answer = await client.call_tool("dc_connection_status", {})
                        # Never write raw status contents, customer data or environment values to a receipt.
                        text = " ".join(c.text for c in answer.content if c.type == "text")
                        error = re.search(r"DCMCP-E[0-9]+", text)
                        result.update(tool_calls=1, status_error=answer.isError,
                                      status_code=error.group(0) if error else None)
                        result["tools"] = await menu(client)
                    result["tool_count"] = len(result["tools"])
                    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(allow_abbrev=False)
    parser.add_argument("--package", type=Path, required=True)
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--status", action="store_true")
    args = parser.parse_args()
    print(json.dumps(asyncio.run(inspect(args.package, args.root, args.status)), sort_keys=True))
