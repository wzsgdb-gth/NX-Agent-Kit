"""Offline tests using the real V2 ticket and selection guards. No NX process."""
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
import task_journal
import workbuddy_cut66 as adapter


class Cuts(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.home = Path(self.enterContext(TemporaryDirectory())).resolve()
        self.enterContext(patch.object(Path, "home", return_value=self.home))
        self.service = serve.StrictMenu("cuts66")
        self.service.expected = serve.installation_id(self.home)
        self.body = dict(id="42", bounds_mm=[-10, -8, 3, 10, 8, 15])
        self.measured = dict(part_id="fixture", snapshot="a" * 64, bodies=[self.body])

        @contextmanager
        def selected():
            token = task_journal.bound_work.set(dict(name="sample.prt"))
            try:
                yield
            finally:
                task_journal.bound_work.reset(token)

        work = [123, "fixture"]
        self.runtime = SimpleNamespace(
            selection=(work, self.measured["snapshot"]), references={"selected": "42"},
            tracker=SimpleNamespace(selected=selected, work_id=work),
            live_read={"nx_status": dict(work_pid=123, work_id="fixture"),
                       "nx_measure": self.measured}.__getitem__,
            invalidate=Mock(),
        )
        adapter.register(self.service, self.home, self.runtime)
        self.base = dict(count=4, operation="subtract", target="selected",
                         shape=dict(kind="cyl", origin=[4, 0, 2], d=2, h=14))

    async def stage(self, **changes):
        _, result = await self.service.call_tool("nx_pattern", self.base | changes)
        self.assertEqual(result["state"], "pending_manual_review")
        self.assertFalse(result["model_modified"])
        ticket = json.loads(task_journal.ticket().read_bytes())
        self.assertNotIn("approval", ticket)
        self.assertEqual(ticket["bound_work"], {"name": "sample.prt"})
        self.assertEqual(ticket["job"]["snapshot"], "a" * 64)
        self.assertEqual(ticket["job"]["params"]["target"], "42")
        return ticket["job"]

    async def test_schema(self):
        tools = await self.service.list_tools()
        self.assertEqual([tool.name for tool in tools], ["nx_pattern"])
        baseline = Path(__file__).resolve().parents[2] / "docs/tools.json"
        if baseline.exists():
            spec = next(r["inputSchema"] for r in json.loads(baseline.read_bytes()) if r["name"] == tools[0].name)
            self.assertTrue(migration_schema.compare(spec, tools[0].inputSchema)["equal"])

    async def test_circle(self):
        job = await self.stage(axis=[0,0,-1], start_angle=90)
        self.assertEqual(job["kind"], "circular_through")
        self.assertEqual(job["params"]["start_angle"], 270)
        self.assertEqual(job["params"]["pcd"], 8)

    async def test_line(self):
        job = await self.stage(type="linear", step=[-3,0,0])
        self.assertEqual(job["kind"], "linear_through")
        self.assertEqual(job["params"]["dx"], -3)

    async def test_reject(self):
        for change in (dict(target="unknown"), dict(operation="create"), dict(angle=180),
                       dict(shape=self.base["shape"] | dict(h=10)), dict(count=33),
                       dict(type="linear",step=[1,0,0]),dict(axis=[0,1,0])):
            with self.subTest(change=change), self.assertRaises((ValueError, ToolError)):
                await self.service.call_tool("nx_pattern", self.base | change)
            self.assertFalse(task_journal.ticket().exists())

    async def test_stale_snapshot(self):
        self.measured["snapshot"] = "b" * 64
        with self.assertRaises((ValueError, ToolError)):
            await self.service.call_tool("nx_pattern", self.base)
        self.runtime.invalidate.assert_called_once()
        self.assertFalse(task_journal.ticket().exists())
