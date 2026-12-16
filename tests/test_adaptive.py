"""No NX installation, session descriptor or commercial license required."""
import os
import sys
from pathlib import Path
from types import SimpleNamespace as NS
from unittest import IsolatedAsyncioTestCase, main
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "third_party/nx12bridge/src"))
from nx_mcp.server import create_server
from nx_mcp.session_probe import inspect_session
from mcp.server.mcpserver.exceptions import ToolError


class Simulated:
    def __init__(self):
        self.session = NS(Parts=NS(Work=None))
        self.nx_version = "sim-A"
        self._handlers = dict.fromkeys(("nx_status", "nx_extrude", "nx_motion_setup",
                                        "nx_exec", "nx_shell", "nx_list_bodies", "nx_hole"))
        self.modules = {}
        self.calls = []

    async def call(self, name, args):
        if name == "nx_session_profile":
            return inspect_session(self, self.modules.__getitem__)
        self.calls.append(name)
        return {"objects": []}


class AdaptiveTests(IsolatedAsyncioTestCase):
    def setUp(self):
        self.bridge = Simulated()
        self.server = create_server(self.bridge)

    async def names(self):
        return {t.name for t in await self.server.list_tools()}

    async def test_session_change(self):
        before = await self.names()
        self.assertFalse({"nx_motion_setup", "nx_extrude", "nx_export_pdf", "nx_shell"} & before)
        self.bridge.nx_version = "sim-B"
        self.bridge.modules["NXOpen.Motion"] = object()
        self.bridge.session.Parts.Work = NS(Features=NS(CreateExtrudeBuilder=lambda: None))
        after = await self.names()
        self.assertTrue({"nx_extrude", "nx_motion_setup"} <= after)
        self.assertNotIn("nx_hole", after)
        self.assertEqual((await self.server.snapshot())[1]["nx_version"], "sim-B")
        self.bridge.session.Parts.Work = None
        with self.assertRaises(ToolError):
            await self.server.call_tool("nx_extrude", {})
        self.assertFalse(self.bridge.calls)

    async def test_recheck(self):
        self.assertIn("nx_list_bodies", await self.names())
        await self.server.call_tool("nx_list_bodies", {})
        self.assertEqual(self.bridge.calls, ["nx_list_bodies"])
        del self.bridge._handlers["nx_list_bodies"]
        with self.assertRaises(ToolError):
            await self.server.call_tool("nx_list_bodies", {})
        self.assertEqual(len(self.bridge.calls), 1)

    async def test_scripts(self):
        with patch.dict(os.environ, NX_MCP_ENABLE_SCRIPT_EXECUTION="0"):
            self.assertNotIn("nx_exec", await self.names())
            with self.assertRaises(ToolError):
                await self.server.call_tool("nx_exec", {"code": "pass"})
        with patch.dict(os.environ, NX_MCP_ENABLE_SCRIPT_EXECUTION="1"):
            self.assertIn("nx_exec", await self.names())

    async def test_disconnect(self):
        async def offline(*args):
            raise ConnectionError()
        self.bridge.call = offline
        names = await self.names()
        self.assertIn("nx_toolbox", names)
        self.assertNotIn("nx_list_bodies", names)


if __name__ == "__main__":
    main()
