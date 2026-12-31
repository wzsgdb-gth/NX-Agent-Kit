"""Offline compatibility and isolation checks. No NX and no real review queue."""
from contextlib import contextmanager
import math
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from mcp.server.fastmcp.exceptions import ToolError

import release_mcp
import task_journal
import workbuddy_sketch as sketch


def xy(x, y):
    return dict(x=x, y=y)


class Sketch(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.home = Path(self.enterContext(TemporaryDirectory())).resolve()
        self.enterContext(patch.object(Path, "home", return_value=self.home))
        self.app = sketch.create(self.home)

    def tearDown(self):
        self.assertFalse((self.home / ".nxak-v2" / "pending-task.json").exists())

    async def call(self, name, **args):
        _, result = await self.app.call_tool(name, args)
        return result

    async def reject(self, name, **args):
        with self.assertRaises((ToolError, ValueError), msg=name):
            await self.call(name, **args)

    async def draft(self):
        return (await self.call("nx_sketch_new"))["sketch_id"]

    async def test_menu(self):
        names = {t.name for t in await self.app.list_tools()}
        self.assertEqual(names, set((
            "nx_create_part nx_open_part nx_save_part nx_close_part nx_export_step "
            "nx_create_sketch nx_finish_sketch nx_extrude nx_revolve discard_draft "
            "nx_sketch_line nx_sketch_circle nx_sketch_arc nx_sketch_rectangle "
            "nx_sketch_add_line nx_sketch_add_circle nx_sketch_add_arc "
            "nx_sketch_new nx_sketch_status nx_sketch_solve nx_sketch_close"
        ).split()))
        await self.reject("nx_create_sketch", plane="YZ")
        await self.reject("nx_save_part")
        await self.reject("nx_sketch_close")
        await self.reject("nx_sketch_status", sketch=None)
        await self.reject("nx_sketch_add_circle", cx=0, cy=0, radius=3)
        await self.reject("nx_sketch_add_arc", cx=0, cy=0, radius=3)
        await self.reject("nx_sketch_add_line", x1=0, y1=0, x2=1, y2=1)

    async def test_only(self):
        use = ["nx_create_sketch", "nx_sketch_status"]
        release_mcp.serve.restrict(self.app, use)
        self.assertEqual({t.name for t in await self.app.list_tools()}, set(use))
        key = (await self.call("nx_create_sketch"))["sketch_id"]
        self.assertFalse((await self.call("nx_sketch_status", sketch=key))["finished"])
        await self.reject("nx_sketch_new")
        await self.reject("nx_open_part", path="test.prt")

    async def test_strict_inputs(self):
        key = await self.draft()
        for diameter in ("1", True, -1, 0, math.inf, math.nan):
            await self.reject("nx_sketch_circle", sketch_id=key, center=xy(0, 0), diameter=diameter)
        for center in ('{"x":1,"y":2}', xy("1", 0), xy(True, 0), dict(x=1, y=2, z=3)):
            await self.reject("nx_sketch_circle", sketch_id=key, center=center, diameter=1)
        await self.reject("nx_sketch_arc", sketch_id=key, center=xy(0, 0), radius=2, closure="sector")
        await self.reject("nx_sketch_add_arc", sketch=key, cx=0, cy=0, radius=2, end_deg=360)
        status = await self.call("nx_sketch_status", sketch=key)
        self.assertNotIn("pending_arc", status)
        self.assertEqual(status["circles"], 0)

    async def test_mixed_draft(self):
        key = (await self.call("nx_create_sketch"))["sketch_id"]
        await self.call("nx_sketch_line", sketch_id=key, start=xy(0, 0), end=xy(20, 0))
        await self.reject("nx_sketch_close", sketch=key)
        for a, b, c, d in ((20, 0, 20, 12), (20, 12, 0, 12), (0, 12, 0, 0)):
            await self.call("nx_sketch_add_line", x1=a, y1=b, x2=c, y2=d, sketch=key)
        await self.call("nx_sketch_circle", sketch_id=key, center=xy(5, 5), diameter=4)
        await self.call("nx_sketch_add_circle", sketch=key, cx=15, cy=5, radius=1)
        state = await self.call("nx_sketch_solve", sketch=key)
        self.assertEqual(state["circles_xy_d"], [[xy(5, 5), 4], [xy(15, 5), 2]])
        self.assertFalse(state["native_constraints"])
        await self.reject("nx_sketch_arc", sketch_id=key, center=xy(0, 0), radius=2)
        self.assertTrue((await self.call("nx_sketch_close", sketch=key))["finished"])
        await self.reject("nx_sketch_solve", sketch=key)
        await self.reject("nx_extrude", sketch_id=key, distance=2)
        await self.reject("nx_extrude", sketch_id=key, distance=2, operation="subtract")
        await self.call("discard_draft", sketch_id=key)
        await self.reject("nx_sketch_status", sketch=key)

    async def test_explicit_arc_closures(self):
        a, b = await self.draft(), await self.draft()
        await self.call("nx_sketch_arc", sketch_id=a, center=xy(0, 0), radius=10)
        await self.call("nx_sketch_add_arc", sketch=b, cx=0, cy=0, radius=10)
        await self.reject("nx_finish_sketch", sketch_id=a)
        await self.reject("nx_sketch_rectangle", sketch_id=a, corner1=xy(0, 0), corner2=xy(1, 1))
        await self.reject("nx_sketch_circle", sketch_id=a, center=xy(0, 0), diameter=1)
        await self.reject("nx_sketch_line", sketch_id=a, start=xy(1, 10), end=xy(10, 0))
        await self.call("nx_sketch_add_line", sketch=a, x1=0, y1=10, x2=10, y2=0)
        chord = await self.call("nx_finish_sketch", sketch_id=a)
        self.assertEqual(chord["arc"]["closure"], "chord")
        self.assertAlmostEqual(chord["area_mm2"], 25 * math.pi - 50)
        await self.call("nx_sketch_line", sketch_id=b, start=xy(-10, 0), end=xy(0, 0))
        await self.reject("nx_sketch_close", sketch=b)
        await self.reject("nx_sketch_line", sketch_id=b, start=xy(0, 0), end=xy(0, 10))
        self.assertTrue((await self.call("nx_sketch_status", sketch=b))["radius_added"])
        await self.call("nx_sketch_line", sketch_id=b, start=xy(0, 0), end=xy(10, 0))
        sector = await self.call("nx_sketch_close", sketch=b)
        self.assertEqual(sector["arc"]["closure"], "sector")
        self.assertAlmostEqual(sector["area_mm2"], 50 * math.pi)

    async def test_review_scope(self):
        key = await self.draft()
        await self.call("nx_sketch_rectangle", sketch_id=key, corner1=xy(2, 0), corner2=xy(5, 4))
        args = dict(sketch_id=key, axis_start=xy(0, 0), axis_end=xy(0, 4))
        await self.call("nx_finish_sketch", sketch_id=key)
        await self.reject("nx_revolve", **args)
        await self.reject("nx_revolve", **args, target_body_id="1")
        self.assertTrue((await self.call("nx_sketch_status", sketch=key))["finished"])
        # Inspect argument forwarding inside the selection scope without writing a ticket.
        marker = object()

        @contextmanager
        def selected(_):
            token = task_journal.bound_work.set(marker)
            try:
                yield
            finally:
                task_journal.bound_work.reset(token)

        def inspect(job):
            self.assertIs(task_journal.bound_work.get(), marker)
            self.assertEqual(job["op"], "revolve")
            self.assertEqual(job["angle"], 90)
            self.assertTrue(job["reverse"])
            return {}

        with patch.object(release_mcp.FileSession, "selected", selected), patch(
            "task_tools.stage", side_effect=inspect
        ) as stage:
            for invalid in (dict(reverse="false"), dict(angle="90"), dict(angle=361)):
                await self.reject("nx_revolve", **args, **invalid)
            stage.assert_not_called()
            result = await self.call("nx_revolve", **args, angle=90, reverse=True)
            self.assertAlmostEqual(result["expected_mm3"], 21 * math.pi)
            stage.assert_called_once()
        await self.reject("nx_sketch_status", sketch=key)
