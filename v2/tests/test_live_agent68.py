"""Exercise the optional MCP menu without running NX or accessing user files."""
import asyncio
import unittest
from unittest.mock import patch

import bridge_route68
import live_agent68 as live


class LiveMenu(unittest.TestCase):
    def setUp(self):
        self.target = dict(status="selected", binding="b"*64, process=dict(pid=12, started="17"),
                           installation=dict(fingerprint="a"*64))
        self.scan = self.enterContext(patch.object(bridge_route68, "inspect", return_value=self.target))
        self.connect = self.enterContext(patch.object(live.bridge_connect68, "run"))
        self.app = live.create([])
        self.select = self.app._tool_manager.get_tool("nxak_live_select").fn
        self.call = self.app._tool_manager.get_tool("nxak_live_connect").fn

    def test_pins_used_after_manual_load(self):
        chosen = self.select(pid=12)
        self.connect.return_value = dict(self.target, status="prepared", binding="c"*64,
                                         artifact=dict(dll_sha256="e"*64), connected=False)
        self.assertFalse(self.call(chosen["epoch"])["connected"])
        self.assertNotIn("sha256", self.connect.call_args.kwargs)
        self.connect.return_value = dict(self.target, status="readonly_verified", connected=True,
                                         binding="c"*64, dll_sha256="e"*64)
        self.assertTrue(self.call(chosen["epoch"])["connected"])
        self.assertEqual(self.connect.call_args.kwargs["sha256"], "e"*64)
        self.assertEqual(self.connect.call_args.kwargs["binding"], "c"*64)

    def test_stale_epoch(self):
        old = self.select()
        self.scan.return_value = dict(self.target, binding="f"*64)
        self.assertTrue(self.select()["invalidate_references"])
        with self.assertRaises(ValueError):
            self.call(old["epoch"])
        self.connect.assert_not_called()

    def test_lost_after_heartbeat(self):
        old = self.select()
        self.scan.side_effect = [self.target, dict(status="offline")]
        self.connect.return_value = dict(self.target, connected=True, status="readonly_verified")
        self.assertFalse(self.call(old["epoch"])["connected"])
        with self.assertRaises(ValueError):
            self.call(old["epoch"])
        self.connect.assert_called_once()

    def test_offline_or_ambiguous(self):
        for status in ["offline", "ambiguous"]:
            self.scan.return_value = dict(status=status)
            self.assertNotIn("epoch", self.select())
        self.connect.assert_not_called()

    def test_fixed_menu(self):
        self.assertEqual({t.name for t in asyncio.run(self.app.list_tools())},
                         {"nxak_live_select", "nxak_live_connect"})
        with self.assertRaises(ValueError):
            asyncio.run(self.app.call_tool("nxak_live_select", {"execute": True}))

    def test_release_pinned_grant_once(self):
        app = live.create([], loader=True)
        def tool(name):
            return app._tool_manager.get_tool("nxak_live_" + name).fn
        epoch = tool("select")()["epoch"]
        def verify(*a, **kw):
            kw["on_verified"]("first")
            return dict(self.target, connected=True, status="readonly_verified", dll_sha256="e"*64)
        self.connect.side_effect = verify
        self.assertTrue(tool("connect")(epoch)["connected"])
        with patch.object(live.bridge_connect68.agent_local, "run", return_value={"status":"done"}) as end:
            self.assertEqual(tool("release")(epoch)["status"], "done")
            self.assertEqual(end.call_args.kwargs["expected_readonly_profile"], "first")
            with self.assertRaises(ValueError):
                tool("release")(epoch)
            end.assert_called_once()

    def test_optional_model_menu(self):
        tools = asyncio.run(live.create([], models=True, loader=True).list_tools())
        self.assertEqual(len(tools), 7)
        tool, = [t for t in tools if t.name == "nxak_model_submit"]
        self.assertIn("array_plate", tool.inputSchema["properties"]["shape"]["enum"])
        self.assertIn("epoch", tool.inputSchema["required"])

    def test_job_home_does_not_change_profile(self):
        import tempfile
        from pathlib import Path
        import background
        with tempfile.TemporaryDirectory() as tmp, patch.object(background, "_home", None):
            root = Path(tmp).resolve()
            if root.exists():
                if str(root).isascii():
                    real = Path.home()
                    background.select_home(root)
                    self.assertEqual(background.folder("a"*32).parents[2], root)
                    self.assertEqual(Path.home(), real)
                else:
                    with self.assertRaises(ValueError):
                        background.select_home(root)

    def test_background_schema(self):
        server = live.serve.create("background", None, None)
        submit, = [t for t in asyncio.run(server.list_tools()) if t.name == "nx_background_submit"]
        shapes = submit.inputSchema["properties"]["shape"]["enum"]
        self.assertIn("keyed_pulley", shapes)
        self.assertIn("vpulley", shapes)
