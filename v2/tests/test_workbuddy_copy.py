"""Exercise the copy service against isolated pending tickets. No NX."""
from contextlib import contextmanager
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from mcp.server.fastmcp.exceptions import ToolError

import serve
import solid_ops
import task_journal as tasks
import workbuddy_copy as copies


class CopyTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.home = Path(self.enterContext(TemporaryDirectory())).resolve()
        self.enterContext(patch.object(Path, "home", return_value=self.home))
        self.server = serve.StrictMenu("copy_test")
        self.server.expected = serve.installation_id(self.home)
        self.snapshot = "c" * 64
        self.work = dict(id=[123, "10"], name="synthetic.prt", binding={"exists": False})
        copies.register(self.server, self.home, self.resolve)
        self.point = dict(z=3, x=-2.25, y=4.5)
        self.linear = dict(body_id="current", direction="X", count=4, spacing=2.5)
        self.circular = dict(body_id="current", axis="Z", center=self.point, count=4, angle=360)
        self.mirror = dict(body_id="current", plane="XY")

    @contextmanager
    def resolve(self, ref):
        if ref != "current":
            raise ValueError("stale body")
        token = tasks.bound_work.set(self.work)
        try:
            yield "71", self.snapshot, [0, 0, 0, 2, 2, 2]
        finally:
            tasks.bound_work.reset(token)

    async def stage(self, name, args):
        copies.validate_inputs(name, args)
        _, reply = await self.server.call_tool(name, args)
        path = tasks.ticket()
        self.assertEqual(path, self.home / ".nxak-v2/pending-task.json")
        data = json.loads(path.read_bytes())
        self.assertEqual(reply["task_id"], data["id"])
        self.assertEqual(reply["state"], "pending_manual_review")
        self.assertFalse(reply["model_modified"])
        self.assertNotIn("approval", data)
        self.assertEqual(data["installation_id"], self.server.expected)
        self.assertEqual(data["bound_work"], self.work)
        self.assertIsNone(tasks.bound_work.get())
        self.assertIsNone(tasks.bound_installation.get())
        job = data["job"]
        self.assertEqual(job["snapshot"], self.snapshot)
        self.assertEqual(job["op"], "solid")
        self.assertEqual(job["kind"], reply["kind"])
        self.assertEqual(job["params"]["target"], "71")
        solid_ops.validate(job)
        return job

    async def reject(self, name, args, raw=True):
        if raw:
            with self.assertRaises(ValueError):
                copies.validate_inputs(name, args)
        with self.assertRaises((ValueError, ToolError)):
            await self.server.call_tool(name, args)
        self.assertFalse(tasks.ticket().exists())

    async def test_fields_and_defaults(self):
        menu = {t.name: t.inputSchema for t in await self.server.list_tools()}
        self.assertEqual(menu.keys(), copies.NAMES)
        for name, (required, optional) in copies.FIELDS.items():
            schema = menu[name]
            self.assertEqual(set(schema["required"]), required)
            self.assertEqual(schema["properties"].keys(), optional | required)
            if name != "nx_mirror":
                self.assertEqual(schema["properties"]["count"]["maximum"], 1000)
                self.assertIs(schema["properties"]["reverse"]["default"], False)
            else:
                self.assertEqual(schema["properties"]["offset"]["default"], 0)

    async def test_negative_mirror(self):
        job = await self.stage("nx_mirror", dict(self.mirror, plane="XZ", offset=-4.5))
        self.assertEqual(job["kind"], "mirror")
        self.assertEqual(job["params"], dict(target="71", plane="XZ", shift=-4.5))

    async def test_default_mirror_and_pending_collision(self):
        job = await self.stage("nx_mirror", self.mirror)
        self.assertEqual(job["params"]["shift"], 0)
        before = tasks.ticket().read_bytes()
        with self.assertRaises(ToolError):
            await self.server.call_tool("nx_linear_pattern", self.linear)
        self.assertEqual(tasks.ticket().read_bytes(), before)

    async def test_linear(self):
        job = await self.stage("nx_linear_pattern", dict(self.linear, direction="Y", reverse=True))
        self.assertEqual(job["kind"], "linear")
        self.assertEqual(job["params"], dict(target="71", axis="Y", count=4, spacing=2.5, reverse=True))
        self.assertEqual(solid_ops.offsets(job["params"]), [-2.5, -5, -7.5])

    async def test_full_circle(self):
        job = await self.stage("nx_circular_pattern", self.circular)
        self.assertEqual(job["kind"], "circular")
        self.assertEqual(job["params"], dict(target="71", axis="Z", count=4,
                                             center=[-2.25, 4.5, 3], angle=360, reverse=False))
        self.assertEqual(solid_ops.offsets(job["params"]), [90, 180, 270])

    async def test_partial_reverse(self):
        job = await self.stage("nx_circular_pattern", dict(self.circular, angle=135, reverse=True))
        self.assertEqual(solid_ops.offsets(job["params"]), [-45, -90, -135])

    async def test_invalid_patterns(self):
        for field, bad in [("count", [True, 1, 2.0, 33, 1001, "3"]),
                           ("spacing", [False, 0, 0.001, "2", float("nan")]),
                           ("reverse", [1, "true", None]), ("direction", ["x", "XY"])]:
            for value in bad:
                await self.reject("nx_linear_pattern", dict(self.linear, **{field: value}))
        for center in (dict(self.point, unit="mm"), {"x": 1, "y": 2}, [1, 2, 3],
                       dict(self.point, z=True), dict(self.point, x=float("inf"))):
            await self.reject("nx_circular_pattern", dict(self.circular, center=center))
        for angle in (-1, 0, 0.001, 361, True, "15", float("nan")):
            await self.reject("nx_circular_pattern", dict(self.circular, angle=angle))

    async def test_no_ignored_fields(self):
        for changes in (dict(snapshot=self.snapshot), dict(operation="unite"), dict(reverse=True),
                        dict(plane="ZX"), dict(offset=False), dict(offset=100001), dict(body_id="")):
            await self.reject("nx_mirror", dict(self.mirror, **changes))

    async def test_stale_or_unbound(self):
        for ref in ("old", "71"):
            await self.reject("nx_mirror", dict(self.mirror, body_id=ref), raw=False)
        self.snapshot = "missing"
        await self.reject("nx_mirror", self.mirror, raw=False)
        self.snapshot = "d" * 64
        self.server.expected = "wrong"
        await self.reject("nx_mirror", self.mirror, raw=False)
        self.server.expected = serve.installation_id(self.home)
        self.work = None
        await self.reject("nx_mirror", self.mirror, raw=False)


if __name__ == "__main__":
    unittest.main()
