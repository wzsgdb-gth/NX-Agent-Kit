"""Session-aware MCP discovery and dispatch. No version-number allowlist."""
import asyncio
import os
from contextvars import ContextVar
from importlib.util import find_spec
from pathlib import Path

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from nx_mcp.bridge import (BridgeClient, BridgeDescriptor, DescriptorBridgeClient,
                           BRIDGE_PROTOCOL_VERSION)

ROOT = Path(__file__).resolve().parents[4]
GUI = ROOT / "workspace/reducer_v1/bg"


class SessionRouter:
    def __init__(self, bridge):
        self.bridge = bridge
        self.bound = ContextVar("current_nx", default=None)

    def pin(self):
        # Use the same authenticated endpoint for probe and action even after a restart.
        if not isinstance(self.bridge, DescriptorBridgeClient):
            return self.bridge
        desc = BridgeDescriptor.read(self.bridge.descriptor_path)
        if desc.protocol_version != BRIDGE_PROTOCOL_VERSION:
            raise ValueError("protocol mismatch")
        return BridgeClient(desc.host, desc.port, token=desc.token, timeout=self.bridge.timeout)

    async def call(self, method, params):
        return await (self.bound.get() or self.bridge).call(method, params)


def local_tools():
    names = {"nx_toolbox", "nx_status", "nx_background_status", "nx_background_result"}
    base = os.environ.get("UGII_BASE_DIR")
    if base and (Path(base) / "NXBIN/run_journal.exe").is_file():
        names.add("nx_background_submit")
    if (GUI / "gui_observe.py").is_file():
        names.add("nx_gui_observe")
    if (GUI / "gui_cancel_acceptance.py").is_file():
        names.add("nx_gui_cancel_open_dialog")
    if (GUI / "gui_pywinauto_observe.py").is_file() and find_spec("pywinauto"):
        names.add("nx_gui_observe_pywinauto")
    return names


class AdaptiveServer(MCPServer):
    def __init__(self, *args, router, **kwargs):
        super().__init__(*args, **kwargs)
        self.router = router

        @self.tool()
        async def nx_toolbox() -> dict:
            """Inspect NX version, API checks and hidden tools. Refresh tools/list after changes."""
            _, report = await self.snapshot()
            return report

    async def snapshot(self):
        catalog = {t.name for t in await super().list_tools()}
        allowed = local_tools()
        endpoint = None
        report = {"state": "offline", "nx_version": None}
        blocked = {}
        try:
            endpoint = self.router.pin()
            data = await asyncio.wait_for(endpoint.call("nx_session_profile", {}), 3)
            if (data.get("schema") != 1 or not isinstance(data["handlers"], list)
                    or not all(isinstance(x, str) for x in data["handlers"])
                    or not isinstance(data["blocked"], dict)):
                raise ValueError("incompatible profile")
            blocked = dict(data["blocked"])
            report.update(state="connected", nx_version=data["nx_version"],
                          python=data["python"], work_part=data["work_part"],
                          api_checks=data["checked"])
            allowed.update(set(data["handlers"]) - blocked.keys())
        except Exception as error:
            report.update(reason=type(error).__name__,
                          hint="Start the bundled Python Journal. Check session and protocol.")
        if os.getenv("NX_MCP_ENABLE_SCRIPT_EXECUTION") != "1":
            for name in ("nx_exec", "nx_gui_script", "nx_script_execute", "nx_batch"):
                blocked[name] = "script or batch disabled by default"
        allowed = (catalog & allowed) - blocked.keys()
        report.update(visible=sorted(allowed),
                      hidden={n: blocked.get(n, "no session handler or local dependency")
                              for n in sorted(catalog - allowed)})
        return endpoint, report

    async def list_tools(self):
        _, report = await self.snapshot()
        return [t for t in await super().list_tools() if t.name in report["visible"]]

    async def call_tool(self, name, arguments, context=None):
        if name in local_tools():
            return await super().call_tool(name, arguments, context)
        endpoint, report = await self.snapshot()
        if name not in report["visible"]:
            raise ToolError("NX tool unavailable: " + report["hidden"].get(name, "unknown tool"))
        token = self.router.bound.set(endpoint)
        try:
            return await super().call_tool(name, arguments, context)
        finally:
            self.router.bound.reset(token)
