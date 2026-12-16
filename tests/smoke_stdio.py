"""Verify a stdio MCP handshake and tool listing without a running NX."""
import asyncio
import os
import sys
import tempfile
from pathlib import Path

from mcp import ClientSession, StdioServerParameters, stdio_client


async def main():
    root = Path(__file__).resolve().parents[1]
    with tempfile.TemporaryDirectory() as directory:
        params = StdioServerParameters(
            command=sys.executable,
            args=[str(root / "src" / "launch_nx_mcp.py")],
            cwd=directory,
            env={
                **os.environ,
                "NX_MCP_BACKEND": "python",
                "NX_MCP_WORKSPACE": directory, "LOCALAPPDATA": directory,
            },
        )
        async with stdio_client(params) as (reader, writer):
            async with ClientSession(reader, writer) as session:
                await session.initialize()
                listing = await session.list_tools()
                names = {tool.name for tool in listing.tools}
                missing = {"nx_status", "nx_toolbox"} - names
                if missing:
                    raise RuntimeError(f"Missing required tools: {sorted(missing)}")
                result = await session.call_tool("nx_toolbox", {})
                if result.is_error:
                    raise RuntimeError("nx_toolbox failed")
                assert "nx_list_bodies" not in names
                from test_adaptive import Simulated
                from nx_mcp.bridge import BridgeServer, BridgeDescriptor
                from nx_mcp.nx_bridge import NXOpenExecutor
                fake = Simulated()
                fake._handlers = {"nx_list_bodies": None}
                def dispatch(method, args):
                    if method == "nx_session_profile":
                        return NXOpenExecutor.execute(fake, method, args)
                    assert method == "nx_list_bodies"
                    return {"objects": []}
                desc = BridgeDescriptor.create(1, "sim-A")
                bridge = BridgeServer(dispatch, token=desc.token)
                bridge.start()
                try:
                    desc.port = bridge.port
                    desc.write(Path(directory) / "nx-mcp/bridge.json")
                    active = {t.name for t in (await session.list_tools()).tools}
                    assert "nx_list_bodies" in active
                    assert not (await session.call_tool("nx_list_bodies", {})).is_error
                    fake._handlers = {"nx_list_features": None}
                    fake.nx_version = "sim-B"
                    changed = {t.name for t in (await session.list_tools()).tools}
                    assert "nx_list_features" in changed and "nx_list_bodies" not in changed
                    assert (await session.call_tool("nx_list_bodies", {})).is_error
                    print("MCP stdio + simulated bridge: offline -> A -> B passed.")
                finally:
                    bridge.stop()


if __name__ == "__main__":
    asyncio.run(asyncio.wait_for(main(), timeout=20))



