"""V1 adapter checks against temporary V2 tickets. No NX session or approvals."""
from contextlib import contextmanager
import json
import math
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch

from mcp.server.fastmcp.exceptions import ToolError

import serve
import task_journal as tasks
import workbuddy_edit as edit
import workshop


class Menu(serve.StrictMenu):
    async def call_tool(self, name, arguments):
        edit.validate_inputs(name, arguments)
        return await super().call_tool(name, arguments)


class Edit(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.home = Path(self.enterContext(TemporaryDirectory())).resolve()
        self.enterContext(patch.object(Path, "home", return_value=self.home))
        self.app = Menu("edit_test")
        self.app.expected = serve.installation_id(self.home)
        self.bounds = [0, 0, 3, 20, 12, 11]
        self.center = dict(x=10, y=6)
        self.seen = []
        edit.register(self.app, self.home, self.resolve)

    @contextmanager
    def resolve(self, body_id, *, edges=None):
        if body_id != "current" or (edges is not None and not set(edges) <= {0, 1, 2}):
            raise ValueError("unverified selection")
        self.seen.append(edges)
        token = tasks.bound_work.set({"name": "fixture.prt"})
        try:
            yield "42", "b" * 64, self.bounds
        finally:
            tasks.bound_work.reset(token)

    async def stage(self, name, **kwargs):
        _, result = await self.app.call_tool(name, dict(body_id="current", **kwargs))
        self.assertEqual(result["state"], "pending_manual_review")
        self.assertFalse(result["model_modified"])
        path = tasks.ticket()
        self.assertEqual(path.parent, self.home / ".nxak-v2")
        data = json.loads(path.read_bytes())
        self.assertNotIn("approval", data)
        self.assertEqual(data["installation_id"], self.app.expected)
        self.assertEqual(data["bound_work"], {"name": "fixture.prt"})
        self.assertIsNone(tasks.bound_work.get())
        self.assertEqual(data["job"]["params"]["target"], "42")
        self.assertEqual(data["job"]["snapshot"], "b" * 64)
        path.unlink()  # This test's temporary, unexecuted ticket.
        return data["job"], result

    async def reject(self, name, body_id="current", **kwargs):
        with self.assertRaises((ValueError, ToolError), msg=name):
            await self.app.call_tool(name, dict(body_id=body_id, **kwargs))
        self.assertFalse(tasks.ticket().exists())

    async def test_absolute_limits(self):
        self.assertEqual({tool.name for tool in await self.app.list_tools()}, edit.NAMES)
        # V1 intervals refer to the global XY plane, not the bottom z=3.
        for start, depth, offset, height in ((4, 3, 4, 3), (0, 5, 6, 5), (2, 15, 0, 9)):
            job, _ = await self.stage("nx_hole", center=self.center, diameter=4,
                                      depth=depth, start_offset=start)
            self.assertEqual((job["op"], job["kind"]), ("solid", "hole"))
            self.assertEqual(job["params"], dict(target="42", x=10, y=6, d=4,
                                                depth=height, offset=offset))
            top = self.bounds[5] - offset
            self.assertEqual(top - height, start)
            self.assertEqual(top, min(self.bounds[5], start + depth))
        self.bounds[2] = -3
        job, _ = await self.stage("nx_hole", center=self.center, diameter=4, depth=7)
        self.assertEqual(job["params"]["offset"], 4)

    async def test_misses_and_invalid_limits(self):
        for start, depth in ((0, 3), (12, 4), (1.234567, 6), (0, 0), (-1, 9)):
            await self.reject("nx_hole", center=self.center, diameter=4, depth=depth,
                              start_offset=start)
        self.bounds = None
        await self.reject("nx_hole", center=self.center, diameter=4, depth=6)

    async def test_flat_recess(self):
        job, _ = await self.stage("nx_counterbore_hole", center=self.center, hole_diameter=4,
                                  hole_depth=8, counterbore_diameter=8, counterbore_depth=2,
                                  start_offset=1)
        self.assertEqual((job["op"], job["kind"]), ("workshop", "counterbore"))
        self.assertEqual(job["params"], dict(target="42", x=10, y=6, bore=4, outer=8,
                                            depth=8, recess=2, offset=1))

    async def test_conical_recess_direction(self):
        job, result = await self.stage("nx_countersink_hole", center=self.center, hole_diameter=4,
                                       hole_depth=8, countersink_diameter=8,
                                       countersink_angle=60, start_offset=1)
        self.assertEqual((job["op"], job["kind"]), ("workshop", "countersink"))
        self.assertAlmostEqual(result["recess_mm"], 2 * math.sqrt(3))
        ops = Mock()
        body = {"42": Mock(Tag=42)}
        ops.bodies.side_effect = [body, body, dict(body, tool=Mock()), body,
                                  body, dict(body, tool=Mock()), body]
        ops.measure.side_effect = [{"bounds_mm": self.bounds}] + [
            {"volume_mm3": v} for v in (1000, 900, 900, 800)
        ]
        workshop.cut(ops, Mock(), Mock(), job["params"])
        cone, bore = [call.args[2:] for call in ops.create.call_args_list]
        self.assertEqual(cone[0], "cone")
        self.assertEqual((cone[1]["d1"], cone[1]["d2"]), (8, 4))
        self.assertAlmostEqual(cone[1]["h"], 2 * math.sqrt(3))
        self.assertEqual(bore[0], "cylinder")
        self.assertEqual((bore[1]["d"], bore[1]["h"]), (4, 8))
        for _, params in (cone, bore):
            self.assertEqual(params["origin"], [10, 6, 10])
            self.assertEqual(params["dir"], [0, 0, -1])

    async def test_explicit_edges(self):
        for name, key, kind in (("nx_chamfer", "offset", "chamfer"),
                                ("nx_edge_blend", "radius", "blend")):
            job, _ = await self.stage(name, edge_indices=[2, 0], **{key: 0.8})
            self.assertEqual(job["kind"], kind)
            self.assertEqual(self.seen[-1], [2, 0])
            self.assertEqual(job["params"], dict(target="42", size=0.8, indices=[2, 0]))
            await self.reject(name, **{key: 1})
            for indices in (None, [], [3], [0, 0], [True], "[0]", [-1], [80]):
                await self.reject(name, edge_indices=indices, **{key: 1})

    async def test_bad_inputs(self):
        for changes in (dict(body_id="42"), dict(depth="5"), dict(diameter=True),
                        dict(center={"x": 5, "y": False}), dict(center='{"x":5,"y":6}'),
                        dict(snapshot="b" * 64)):
            args = dict(diameter=4, depth=8, center=self.center)
            await self.reject("nx_hole", **dict(args, **changes))
        await self.reject("nx_counterbore_hole", center=self.center, hole_diameter=4,
                          hole_depth=8, counterbore_diameter=8, counterbore_depth=8)
        await self.reject("nx_countersink_hole", center=self.center, hole_diameter=4,
                          hole_depth=8, countersink_diameter=3)
