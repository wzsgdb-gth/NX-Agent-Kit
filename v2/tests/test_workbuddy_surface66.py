"""Check V2 surface staging without opening NX or touching a real queue."""
from contextlib import contextmanager
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from mcp.server.fastmcp.exceptions import ToolError

import migration_schema
import serve
import task_journal as tasks
import workbuddy_surface66 as adapter
import workshop


class Surface(unittest.IsolatedAsyncioTestCase):
    def test_integer_profiles_reach_nx_as_doubles(self):
        part, nx = Mock(), Mock()
        params = adapter.circles(dict(body="sheet", profiles=[
            dict(center=[60, 0, z], r=10) for z in (0, 20)]))
        with patch.object(workshop, "sheets", side_effect=[[], [SimpleNamespace(Tag=42)]]):
            workshop.surface(Mock(), nx, part, "loft", params, None)
        self.assertEqual(nx.Point3d.call_count, 4)
        for call in nx.Point3d.call_args_list:
            self.assertTrue(all(type(v) is float for v in call.args))
        self.assertEqual(part.Curves.CreateArc.call_count, 2)
        for call in part.Curves.CreateArc.call_args_list:
            self.assertIs(type(call.args[3]), float)

    def setUp(self):
        home = Path(self.enterContext(TemporaryDirectory())).resolve()
        self.enterContext(patch.object(Path, "home", return_value=home))
        self.service = serve.StrictMenu("surface66")
        self.service.expected = serve.installation_id(home)
        self.work = [123, "42"]

        @contextmanager
        def selected():
            token = tasks.bound_work.set(dict(name="sample.prt", id=self.work))
            try:
                yield
            finally:
                tasks.bound_work.reset(token)

        self.rows = [dict(id="43", faces=["44", "45"])]
        self.data = dict(nx_status=dict(work_pid=123, work_id="42"),
                         nx_sheet_bodies=dict(sheets=self.rows, snapshot=workshop.stamp(self.work + [self.rows])))
        self.app = SimpleNamespace(tracker=SimpleNamespace(selected=selected, work_id=self.work),
                                   live_read=self.data.__getitem__, invalidate=Mock())
        adapter.register(self.service, home, self.app)
        self.profiles = [dict(r=10), dict(type="circle", center=[1, 2, 20], r=7)]

    async def stage(self, name, **args):
        _, result = await self.service.call_tool(name, args)
        self.assertEqual(result["state"], "pending_manual_review")
        self.assertFalse(result["model_modified"])
        ticket = json.loads(tasks.ticket().read_bytes())
        self.assertNotIn("approval", ticket)
        self.assertEqual(ticket["bound_work"]["id"], self.work)
        self.assertEqual(ticket["installation_id"], self.service.expected)
        job = ticket["job"]
        workshop.validate(job)
        self.assertEqual(job["kind"], name[3:])
        return job

    async def reject(self, name, **args):
        with self.assertRaises((ToolError, TypeError, ValueError)):
            await self.service.call_tool(name, args)
        self.assertFalse(tasks.ticket().exists())

    async def test_schema(self):
        tools = await self.service.list_tools()
        self.assertEqual({t.name for t in tools}, adapter.NAMES)
        baseline = Path(__file__).resolve().parents[2] / "docs/tools.json"
        if baseline.exists():
            specs = {r["name"]: r["inputSchema"] for r in json.loads(baseline.read_bytes())}
            for tool in tools:
                self.assertTrue(migration_schema.compare(specs[tool.name], tool.inputSchema)["equal"], tool.name)

    async def test_solid(self):
        job = await self.stage("nx_loft", profiles=self.profiles)
        self.assertIsNone(job["snapshot"])
        self.assertEqual(job["params"], dict(body="solid", profiles=[dict(x=0, y=0, z=0, r=10),
                                                                    dict(x=1, y=2, z=20, r=7)]))

    async def test_sheet(self):
        job = await self.stage("nx_loft", profiles=self.profiles, body="sheet")
        self.assertEqual(job["params"]["body"], "sheet")

    async def test_reject_unsupported_loft(self):
        for changes in (dict(target="43"), dict(operation="unite"), dict(arc_segments=5),
                        dict(ellipse_segments=7), dict(profiles=self.profiles[::-1]),
                        dict(profiles=self.profiles[:1])):
            await self.reject("nx_loft", **(dict(profiles=self.profiles) | changes))
        for change in (dict(type="ellipse"), dict(r=True), dict(r=0), dict(normal=[0, 0, 1]),
                       dict(center=[2, 3]), dict(center=[2, 3, 0.001])):
            await self.reject("nx_loft", profiles=[self.profiles[0], self.profiles[1] | change])

    async def test_thicken(self):
        job = await self.stage("nx_thicken", thickness=1, reverse=True)
        self.assertEqual(job["snapshot"], self.data["nx_sheet_bodies"]["snapshot"])
        self.assertEqual(job["params"], dict(target="43", thickness=1, reverse=True))

    async def test_reject_unsupported_thicken(self):
        for args in (dict(body="43"), dict(faces=["44"]), dict(tolerance=0.02),
                     dict(reverse=1), dict(thickness=0), dict(thickness=True)):
            await self.reject("nx_thicken", **(dict(thickness=1) | args))

    async def test_sheet_count_and_faces(self):
        for rows in ([], self.rows * 2, [dict(id="43", faces=[])], [dict(id="43", faces=["44", "44"])]):
            self.data["nx_sheet_bodies"] = dict(sheets=rows, snapshot=workshop.stamp(self.work + [rows]))
            await self.reject("nx_thicken", thickness=1)

    async def test_stale_snapshot(self):
        self.rows[0]["faces"].pop()
        await self.reject("nx_thicken", thickness=1)

    async def test_changed_work_between_reads(self):
        self.app.live_read = Mock(side_effect=[self.data["nx_status"], self.data["nx_sheet_bodies"],
                                               dict(work_pid=124, work_id="42")])
        await self.reject("nx_thicken", thickness=1)
        self.app.invalidate.assert_called_once()

    async def test_other_part(self):
        self.app.tracker.work_id = [123, "47"]
        await self.reject("nx_loft", profiles=self.profiles)
        self.app.invalidate.assert_called_once()
