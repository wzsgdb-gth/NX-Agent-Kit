"""Developer-only tool discovery for a trusted local MVP-001.1 runtime.

Runs the old launcher in a temporary workspace. Only initialize and tools/list
are sent. No tool invocation, bridge loading, or changes to the old checkout.
"""
import argparse
import asyncio
from datetime import timedelta
import json
import os
from pathlib import Path
import re
import sys
import tempfile

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client


def unique(pairs):
    data = dict(pairs)
    if len(data) != len(pairs):
        raise ValueError("duplicate release key")
    return data


def allowlist(raw):
    data = json.loads(raw, object_pairs_hook=unique)
    if type(data) is not dict or set(data) != {"tools"}:
        raise ValueError("invalid release policy")
    names = data["tools"]
    if (type(names) is not list or not 1 <= len(names) <= 4096
            or any(type(name) is not str or not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]{0,127}", name)
                   for name in names) or len(names) != len(set(names))):
        raise ValueError("invalid release names")
    return set(names)


async def collect(client, expected):
    await client.initialize()
    rows = {}
    cursors = set()
    cursor = None
    for _ in range(128):
        page = await client.list_tools(cursor=cursor)
        for tool in page.tools:
            if tool.name in rows or tool.name not in expected:
                raise ValueError("unexpected or duplicate tool")
            rows[tool.name] = {"name": tool.name, "inputSchema": tool.inputSchema}
        cursor = page.nextCursor
        if cursor is None:
            if rows.keys() != expected:
                raise ValueError("incomplete tool list")
            return {"tools": [rows[name] for name in sorted(rows)]}
        if not cursor or cursor in cursors:
            raise ValueError("invalid cursor")
        cursors.add(cursor)
    raise ValueError("too many pages")


async def discover(launcher, folder, expected, server_python):
    env = {name: str(folder) for name in
           ("HOME", "USERPROFILE", "APPDATA", "LOCALAPPDATA", "TEMP", "TMP", "NX_MCP_WORKSPACE")}
    env.update(HOMEDRIVE=folder.drive, HOMEPATH=str(folder)[len(folder.drive):], NX_MCP_BACKEND="python")
    # The legacy launcher imports release_gate as a sibling. Restore only its
    # own source directory under isolated Python, never the working directory.
    boot = ("import runpy,sys,pathlib; p=sys.argv.pop(1);"
            "sys.path.insert(0,str(pathlib.Path(p).parent));runpy.run_path(p,run_name='__main__')")
    params = StdioServerParameters(command=str(server_python), cwd=str(folder), env=env,
                                   args=["-I", "-B", "-X", "utf8", "-c", boot, str(launcher)])
    async with asyncio.timeout(60):
        with open(os.devnull, "w") as sink:
            async with stdio_client(params, errlog=sink) as (reader, writer):
                async with ClientSession(reader, writer, read_timeout_seconds=timedelta(seconds=20)) as client:
                    return await collect(client, expected)


def run(runtime, server_python):
    server_python = server_python.resolve(strict=True)
    if not server_python.is_file():
        raise ValueError("missing server interpreter")
    runtime = runtime.resolve(strict=True)
    launcher = runtime / "src/launch_nx_mcp.py"
    policy = runtime / "RELEASE_TOOL_ALLOWLIST.json"
    if not launcher.is_file() or not (launcher.parent / "release_gate.py").is_file():
        raise ValueError("missing release launcher")
    raw = policy.read_bytes()
    expected = allowlist(raw)
    with tempfile.TemporaryDirectory(prefix="nxak-catalog-") as temp:
        data = asyncio.run(discover(launcher, Path(temp).resolve(), expected, server_python))
    if policy.read_bytes() != raw:
        raise ValueError("release policy changed")
    output = json.dumps(data, allow_nan=False, separators=(",", ":"))
    if len(output) + 2 > 4194304:
        raise ValueError("catalog too large")
    return output


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--runtime", type=Path, required=True)
    parser.add_argument("--server-python", type=Path, default=Path(sys.executable),
                        help="trusted interpreter with the V1 release dependencies")
    args = parser.parse_args()
    try:
        print(run(args.runtime, args.server_python))
    except Exception as exc:
        parser.exit(2, "Release catalog unverified (" + type(exc).__name__ + ")\n")
