"""Offline contracts and reviewed-ticket checks for the legacy pulley adapter."""
import json
import production
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from mcp.server.fastmcp.exceptions import ToolError

import migration_schema
import release_mcp
import serve
import task_journal as tasks
import workbuddy_pulley663 as profile


class Pulley(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        home = Path(self.enterContext(TemporaryDirectory())).resolve()
        self.enterContext(patch.object(Path, "home", return_value=home))
        self.menu = serve.StrictMenu("profile663")
        self.menu.expected = serve.installation_id(home)
        self.session = release_mcp.FileSession(self.menu.expected, "sample.prt",
                                              tasks.file_binding(dict(op="save", path="sample.prt")))
        self.session.work_id = [12, "34"]
        profile.register(self.menu, home, self.session)

    async def test_default(self):
        _, result = await self.menu.call_tool("nx_vpulley", {})
        self.assertEqual(result["state"], "pending_manual_review")
        self.assertFalse(result["model_modified"])
        job = json.loads(tasks.ticket().read_bytes())["job"]
        self.assertEqual(job["kind"], "keyed_pulley")
        polygon, volume, cutter = production.keyed_profile(job["params"])
        self.assertEqual(len(polygon), 32)
        self.assertEqual(cutter["origin"], [-70.5, -6, 20])
        self.assertEqual(result["expected_volumes_mm3"], [volume])
        self.assertTrue(1500000 < volume < 2200000)

    async def test_schema(self):
        baseline = Path(__file__).resolve().parents[2] / "docs/tools.json"
        tool, = await self.menu.list_tools()
        if baseline.exists():
            spec = next(t["inputSchema"] for t in json.loads(baseline.read_bytes()) if t["name"] == tool.name)
            self.assertTrue(migration_schema.compare(spec, tool.inputSchema)["equal"])

    async def test_invalid(self):
        for args in (dict(light_holes=3), dict(filename="save.prt"), dict(grooves=0),
                     dict(hub_w=10), dict(key_w=20), dict(angle=90), dict(bore=100)):
            with self.subTest(args=args), self.assertRaises((ToolError, ValueError)):
                await self.menu.call_tool("nx_vpulley", args)
            self.assertFalse(tasks.ticket().exists())
        for args in (dict(grooves=True), dict(key_h="4"), dict(unknown=True)):
            with self.assertRaises(ValueError):
                profile.validate_inputs("nx_vpulley", args)
