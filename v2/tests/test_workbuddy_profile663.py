"""Offline contracts and reviewed-ticket checks for the legacy polygon adapter."""
import json
import math
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from mcp.server.fastmcp.exceptions import ToolError

import migration_schema
import release_mcp
import serve
import task_journal as tasks
import workbuddy_profile663 as profile


class Profiles(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        home = Path(self.enterContext(TemporaryDirectory())).resolve()
        self.enterContext(patch.object(Path, "home", return_value=home))
        self.menu = serve.StrictMenu("profile663")
        self.menu.expected = serve.installation_id(home)
        self.session = release_mcp.FileSession(self.menu.expected, "sample.prt",
                                              tasks.file_binding(dict(op="save", path="sample.prt")))
        self.session.work_id = [12, "34"]
        profile.register(self.menu, home, self.session)
        self.plate = dict(points=[[0, 0], [20, 0], [20, 12], [0, 12]], distance=5)
        self.tube = dict(points=[[0, 3], [20, 3], [20, 6], [0, 6]], axis_dir=[1, 0, 0])

    async def stage(self, name, args, expected):
        profile.validate_inputs(name, args)
        _, reply = await self.menu.call_tool(name, args)
        self.assertFalse(reply["model_modified"])
        self.assertEqual(reply["state"], "pending_manual_review")
        self.assertAlmostEqual(reply["expected_mm3"], expected)
        ticket = json.loads(tasks.ticket().read_bytes())
        self.assertNotIn("approval", ticket)
        self.assertEqual(ticket["installation_id"], self.menu.expected)
        self.assertEqual(ticket["bound_work"]["id"], [12, "34"])
        self.assertEqual(ticket["id"], reply["task_id"])
        return ticket["job"]

    async def test_schema(self):
        found = {tool.name: tool.inputSchema for tool in await self.menu.list_tools()}
        self.assertEqual(set(found), profile.NAMES)
        baseline = Path(__file__).resolve().parents[2] / "docs/tools.json"
        if baseline.exists():
            source = {r["name"]: r["inputSchema"] for r in json.loads(baseline.read_bytes())}
            for key in found:
                self.assertTrue(migration_schema.compare(source[key], found[key])["equal"])

    async def test_open_plate(self):
        job = await self.stage(profile.EXTRUDE, self.plate, 1200)
        self.assertEqual(job["op"], "extrude")
        self.assertFalse(job["reverse"])
        self.assertEqual(job["lines"][-1], [dict(x=0, y=12), dict(x=0, y=0)])

    async def test_closed_plate_negative_z(self):
        args = dict(points=[[0, 0, 0], [10, 0, 0], [0, 4, 0], [0, 0, 0]], dir=[0, 0, -1], distance=3)
        job = await self.stage(profile.EXTRUDE, args, 60)
        self.assertTrue(job["reverse"])
        self.assertEqual(len(job["lines"]), 3)

    async def test_tube(self):
        job = await self.stage(profile.REVOLVE, self.tube, 540 * math.pi)
        self.assertEqual(job["axis_start"], dict(x=0, y=0))
        self.assertEqual(job["axis_end"], dict(x=1, y=0))
        self.assertEqual(job["angle"], 360)

    async def test_translated_partial_axis(self):
        args = self.tube | dict(axis_point=[3, 1, 0], axis_dir=[-2, 0, 0], angle=180)
        job = await self.stage(profile.REVOLVE, args, 210 * math.pi)
        self.assertEqual(job["axis_end"], dict(x=1, y=1))

    async def test_require_session(self):
        self.session.work_id = None
        with self.assertRaises((ValueError, ToolError)):
            await self.menu.call_tool(profile.EXTRUDE, self.plate)
        self.assertFalse(tasks.ticket().exists())

    def test_invalid_profiles(self):
        for points in ([], [[0, 0], [0, 1], [0, 0]], [[0, 0], [2, 2], [0, 2], [2, 0]],
                       [[0, 0], [2, 2], [0, 2, 1]], [[0, 0], [2, True], [0, 2]],
                       [[0, 0], [2, float("nan")], [0, 2]], [[0, 0]] * 66, "[[0,0],[2,2],[0,2]]"):
            with self.subTest(points=points), self.assertRaises(ValueError):
                profile.validate_inputs(profile.EXTRUDE, self.plate | dict(points=points))

    def test_reject_unsupported_or_coerced_values(self):
        for name, args, changes in (
            (profile.EXTRUDE, self.plate, [dict(dir=[1, 0, 0]), dict(distance="5"), dict(symmetric=0),
                                         dict(symmetric=True), dict(dir=[0, 0, True]), dict(distance=-1)]),
            (profile.REVOLVE, self.tube, [dict(axis_dir=None), dict(axis_dir=[0, 0, 0]),
                                        dict(axis_dir=[0, 0, 1]), dict(axis_point=[0, 4, 0]),
                                        dict(angle=361), dict(angle=True), dict(axis_dir="[1,0,0]")]),
        ):
            for change in changes + [dict(target="last"), dict(operation="subtract"), dict(extra=True)]:
                with self.subTest(name=name, change=change), self.assertRaises(ValueError):
                    profile.validate_inputs(name, args | change)
        self.assertFalse(tasks.ticket().exists())
