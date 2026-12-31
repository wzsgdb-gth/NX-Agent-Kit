"""Check the real read-only MCP invocations inside two generated plugin folders.

Run only against a trusted local V2 environment, with the matching V2 Python.
This does not count as a client-side installation or reload receipt.
"""
import argparse
import asyncio
import hashlib
import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parent))

import workbuddy_release_plugin as plugin


async def check(folder, config, tool, root):
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    with TemporaryDirectory() as tmp:
        home = Path(tmp).resolve()
        env = dict.fromkeys(("HOME", "USERPROFILE", "TEMP", "TMP", "APPDATA",
                             "LOCALAPPDATA", "UGII_USER_PROFILE_DIR"), str(home))
        env.update(HOMEDRIVE=home.drive, HOMEPATH=str(home)[len(home.drive):])
        env.update(config["env"])
        command = Path(os.environ["SystemRoot"]) / "System32/WindowsPowerShell/v1.0/powershell.exe"
        plugin.require(command.name == config["command"] and command.is_file())
        params = StdioServerParameters(command=str(command), args=config["args"], env=env, cwd=folder)
        expected = hashlib.sha256(os.path.normcase(str(root)).encode()).hexdigest()[:16]
        with open(os.devnull, "w") as errors:
            async with asyncio.timeout(45), stdio_client(params, errlog=errors) as pipes:
                async with ClientSession(*pipes) as client:
                    await client.initialize()
                    menu = await client.list_tools()
                    plugin.require([i.name for i in menu.tools] == [tool] and not menu.nextCursor)
                    result = await client.call_tool(tool, {})
                    body = result.structuredContent
                    plugin.require(not result.isError and isinstance(body, dict))
                    if tool == "nx_toolbox":
                        plugin.require(body["installation_id"] == expected and body["visible"] == [tool]
                                       and body["state"] == "offline" and body["connected"] is False)
                    else:
                        plugin.require(Path(body["root"]) == root and body["build"]
                                       and body["selected_id"] == f"nx-{expected}-{body['build']}")
                    return tool


async def main():
    parser = argparse.ArgumentParser(allow_abbrev=False)
    for opt in ("package", "archive", "root", "out"):
        parser.add_argument("--" + opt, type=Path, required=True)
    a = parser.parse_args()
    plugin.checked_sources(a.package, a.archive)
    plugin.require(plugin.wb.executable(a.package) == Path(sys.executable))
    tested = {}
    for version in plugin.VERSIONS:
        folder = a.out / version / plugin.NAME
        files = plugin.render(a.package, a.root, version)
        plugin.verify(folder, files)
        servers = json.loads(files["mcp.json"])["mcpServers"]
        tested[version] = await asyncio.gather(*(
            check(folder, servers["nxak2-" + role], tool, a.root)
            for role, tool in plugin.wb.ROLES.items()))
    print(json.dumps(dict(stdio=tested, client_verified=False, cutover_allowed=False)))


if __name__ == "__main__":
    asyncio.run(main())
