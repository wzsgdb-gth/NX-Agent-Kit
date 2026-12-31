"""Offline checks for the V1 metric shape adapter and the native review queue."""
import json
import math
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from mcp.server.fastmcp.exceptions import ToolError

import release_mcp
import serve
import task_journal as tasks
import workbuddy_shapes as shapes


class Menu(serve.StrictMenu):
    async def call_tool(self, name, arguments):
        shapes.validate_inputs(name, arguments)
        return await super().call_tool(name, arguments)


class Shapes(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.home = Path(self.enterContext(TemporaryDirectory())).resolve()
        self.enterContext(patch.object(Path, "home", return_value=self.home))
        self.app = Menu("shapes_test")
        self.app.expected = serve.installation_id(self.home)
        self.part = self.home / ".nxak-v2/test-parts/local.prt"
        self.part.parent.mkdir(parents=True)
        self.part.write_bytes(b"local test fixture")
        binding = tasks.file_binding(dict(op="save", path=self.part.name))
        self.tracker = release_mcp.FileSession(self.app.expected, self.part.name, binding)
        shapes.register(self.app, self.home, self.tracker)

    async def reject(self, name, **args):
        with self.assertRaises((ValueError, ToolError), msg=name):
            await self.app.call_tool(name, args)
        self.assertFalse(tasks.ticket().exists())

    async def stage(self, name, volume, **args):
        _, result = await self.app.call_tool(name, args)
        self.assertEqual(result["state"], "pending_manual_review")
        self.assertIs(result["model_modified"], False)
        path = tasks.ticket()
        self.assertEqual(path.parent, self.home / ".nxak-v2")
        data = json.loads(path.read_bytes())
        self.assertEqual(data["installation_id"], self.app.expected)
        self.assertEqual(data["bound_work"]["binding"], self.tracker.binding)
        self.assertEqual(data["bound_work"]["name"], self.part.name)
        self.assertNotIn("approval", data)
        self.assertIsNone(tasks.bound_work.get())
        job = data["job"]
        self.assertEqual(job["kind"], name[3:])
        if name in ("nx_shaft", "nx_tube"):
            self.assertEqual(job["op"], "production")
            self.assertAlmostEqual(result["expected_volumes_mm3"][0], volume)
        else:
            self.assertEqual(job["op"], "solid")
            self.assertAlmostEqual(result["expected_mm3"], volume)
        path.unlink()  # Only the temporary, unexecuted fixture ticket.
        return job["params"]

    async def test_menu(self):
        self.assertEqual({tool.name for tool in await self.app.list_tools()}, shapes.NAMES)
        self.assertNotIn("nx_vpulley", shapes.NAMES)
        await self.reject("nx_vpulley")

    async def test_primitives(self):
        box = await self.stage("nx_box", 120, l=10, w=6, h=2, center=True, origin=[3, 4, 5])
        self.assertEqual(box["origin"], [-2, 1, 4])
        sphere = await self.stage("nx_sphere", 36 * math.pi, d=6, center=[-4, 1, 2])
        self.assertEqual(sphere, dict(center=[-4, 1, 2], d=6))
        cylinder = await self.stage("nx_cylinder", 45 * math.pi, d=6, h=5)
        self.assertEqual(cylinder, dict(origin=[0, 0, 0], dir=[0, 0, 1], d=6, h=5))
        cone = dict(d1=8, d2=4, h=3, origin=[1, 2, 3], dir=[0, -1, 0])
        self.assertEqual(await self.stage("nx_cone", 28 * math.pi, **cone), cone)

    async def test_rotary(self):
        rows = [{"d": 10, "len": 16}, {"d": 8, "len": 3}]
        shaft = await self.stage("nx_shaft", 448 * math.pi, segments=rows, axis_point=[7, 0, 0])
        self.assertEqual(shaft["origin"], [0, 0, 0])
        self.assertEqual(shaft["dir"], [1, 0, 0])
        self.assertEqual(shaft["segments"], [dict(d=10, l=16), dict(d=8, l=3)])
        tube = dict(od=10, id=6, h=4, origin=[2, -8, 6], dir=[0.6, 0, 0.8])
        self.assertEqual(await self.stage("nx_tube", 64 * math.pi, **tube), tube)

    async def test_unsupported(self):
        for name, args in (
            ("nx_box", dict(l=1, w=1, h=1, center="false")),
            ("nx_box", dict(l=1, w=1, h=1, target="")),
            ("nx_cylinder", dict(d=5, h=10, operation="unite")),
            ("nx_sphere", dict(d="5")),
            ("nx_sphere", dict(d=5, center="[1,2,3]")),
            ("nx_sphere", dict(d=5, center=[1, 2, True])),
            ("nx_cone", dict(d1=5, d2=6, h=10)),
            ("nx_tube", dict(od=6, id=5, h=1, dir=[0, 0, 4])),
            ("nx_tube", dict(od=5, id=5, h=1)),
            ("nx_shaft", dict(segments=[dict(d=10, l=12)])),
            ("nx_shaft", dict(segments=[{"d": 10, "len": True}])),
            ("nx_shaft", dict(segments=[{"d": 10, "len": 12}], axis_point=[0, 2, 0])),
        ):
            await self.reject(name, **args)

    async def test_unbound_and_changed(self):
        self.part.write_bytes(b"unexpected externally modified test file")
        await self.reject("nx_sphere", d=5)
        self.tracker.binding = None
        await self.reject("nx_tube", od=12, id=5, h=3)
