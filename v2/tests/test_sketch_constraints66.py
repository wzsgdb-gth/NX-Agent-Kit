"""Offline opt-in XY constraints through the real draft store and extrusion path."""
import json
import math
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from mcp.server.fastmcp.exceptions import ToolError

import migration_schema
from sketch_constraints66 import CONSTRAINT, DIMENSION, NAMES
import task_journal as tasks
import workbuddy_sketch


class Rules(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.home = Path(self.enterContext(TemporaryDirectory())).resolve()
        self.enterContext(patch.object(Path, "home", return_value=self.home))
        self.app = workbuddy_sketch.create(self.home, constraints=True)

    async def call(self, name, **args):
        _, result = await self.app.call_tool(name, args)
        return result

    async def reject(self, name, **args):
        with self.assertRaises((ValueError, ToolError)):
            await self.call(name, **args)
        self.assertFalse(tasks.ticket().exists())

    async def rectangle(self):
        key = (await self.call("nx_sketch_new"))["sketch_id"]
        await self.call("nx_sketch_rectangle", sketch_id=key, corner1=dict(x=0, y=0), corner2=dict(x=18, y=10))
        return key, await self.call("nx_sketch_status", sketch=key)

    async def test_schema_and_opt_in(self):
        default = workbuddy_sketch.create(self.home)
        self.assertFalse({tool.name for tool in await default.list_tools()} & NAMES)
        found = {tool.name: tool.inputSchema for tool in await self.app.list_tools()}
        self.assertTrue(NAMES <= found.keys())
        baseline = Path(__file__).resolve().parents[2] / "docs/tools.json"
        if baseline.exists():
            schemas = {r["name"]: r["inputSchema"] for r in json.loads(baseline.read_bytes())}
            for name in NAMES:
                self.assertTrue(migration_schema.compare(schemas[name], found[name])["equal"])

    async def test_extrusion_uses_resized_geometry(self):
        key, status = await self.rectangle()
        width = await self.call(DIMENSION, sketch=key, kind="horizontal", ref1=status["line_tags"][0], value=20)
        sized = await self.call(DIMENSION, sketch=key, kind="vertical", ref1={"tag": width["line_tags"][1]}, value=12)
        self.assertFalse(sized["native_constraints"])
        self.assertEqual(sized["vertices"][2], dict(x=20, y=12))
        await self.call("nx_finish_sketch", sketch_id=key)
        await self.reject(DIMENSION, sketch=key, kind="vertical", ref1=sized["line_tags"][1], value=10)
        await self.reject("nx_extrude", sketch_id=key, distance=5)
        session = self.app.file_session
        session.part = "fixture.prt"
        session.binding = tasks.file_binding(dict(op="save", path=session.part))
        session.work_id = [123, "456"]
        reply = await self.call("nx_extrude", sketch_id=key, distance=5)
        self.assertEqual(reply["expected_mm3"], 1200)
        self.assertEqual(reply["state"], "pending_manual_review")
        self.assertFalse(reply["model_modified"])
        receipt = json.loads(tasks.ticket().read_bytes())
        self.assertEqual(receipt["job"]["lines"][1][1], dict(x=20, y=12))
        self.assertNotIn("approval", receipt)

    async def test_alignment_and_atomic_conflict(self):
        key = (await self.call("nx_sketch_new"))["sketch_id"]
        for x, y, u, v in ((0, 0, 10, 1), (10, 1, 11, 8), (11, 8, 0, 8), (0, 8, 0, 0)):
            await self.call("nx_sketch_add_line", sketch=key, x1=x, y1=y, x2=u, y2=v)
        initial = await self.call("nx_sketch_status", sketch=key)
        a = await self.call(CONSTRAINT, sketch=key, kind="horizontal", ref1=initial["line_tags"][0])
        b = await self.call(CONSTRAINT, sketch=key, kind="vertical", ref1=a["line_tags"][1])
        self.assertEqual(b["vertices"][1:3], [dict(x=10, y=0), dict(x=10, y=8)])
        await self.reject(DIMENSION, sketch=key, kind="vertical", ref1=b["line_tags"][0], value=3)
        after = await self.call("nx_sketch_status", sketch=key)
        self.assertEqual(after["vertices"], b["vertices"])
        self.assertEqual(after["rules"], b["rules"])

    async def test_circle_and_collision(self):
        key, initial = await self.rectangle()
        await self.call("nx_sketch_add_circle", sketch=key, cx=5, cy=5, radius=1)
        await self.reject(DIMENSION, sketch=key, kind="horizontal", ref1=initial["line_tags"][0], value=21)
        before = await self.call("nx_sketch_status", sketch=key)
        await self.reject(DIMENSION, sketch=key, kind="radius", ref1=before["line_tags"][0], value=3)
        result = await self.call(DIMENSION, sketch=key, kind="radius", ref1=before["circle_tags"][0], value=2)
        self.assertEqual(result["circles_xy_d"][0][1], 4)
        tag = result["circle_tags"][0]
        await self.reject(DIMENSION, sketch=key, kind="diameter", ref1=tag, value=12)
        after = await self.call("nx_sketch_status", sketch=key)
        self.assertEqual(after["circles_xy_d"], result["circles_xy_d"])

    async def test_wrong_or_expired_reference(self):
        key, status = await self.rectangle()
        old = status["line_tags"][0]
        second, active = await self.rectangle()
        for draft, tag in [(second, old), (key, old), (key, active["line_tags"][0])]:
            await self.reject(CONSTRAINT, sketch=draft, kind="horizontal", ref1=tag)
        await self.call("discard_draft", sketch_id=second)
        await self.reject(CONSTRAINT, sketch=second, kind="horizontal", ref1=active["line_tags"][0])

    async def test_unsupported_arguments(self):
        key, status = await self.rectangle()
        tag = status["line_tags"][0]
        args = dict(sketch=key, kind="horizontal", ref1=tag)
        for change in (dict(kind="parallel"), dict(sketch=None), dict(ref1=True), dict(ref1=0),
                       dict(ref1=str(tag)), dict(ref1={"tag": tag, "point": "start"}),
                       dict(ref2=tag), dict(help_point=[0, 0])):
            await self.reject(CONSTRAINT, **(args | change))
        for val in (None, False, "5", 0, -1, math.inf, math.nan):
            await self.reject(DIMENSION, **args, value=val)
        await self.reject(DIMENSION, **args, value=1, at=[0, 0])
        self.assertEqual((await self.call("nx_sketch_status", sketch=key))["vertices"], status["vertices"])
