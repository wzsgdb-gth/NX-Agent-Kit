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
import workbuddy_hole66 as adapter


class Holes(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.home = Path(self.enterContext(TemporaryDirectory())).resolve()
        self.enterContext(patch.object(Path, "home", return_value=self.home))
        self.service = serve.StrictMenu("holes66")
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
        self.base = dict(d=4, target="selected", origin=[0, 0, 3])

    async def stage(self, **changes):
        _, result = await self.service.call_tool("nx_legacy_hole", self.base | changes)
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
        self.assertEqual([tool.name for tool in tools], ["nx_legacy_hole"])
        baseline = Path(__file__).resolve().parents[2] / "docs/tools.json"
        if baseline.exists():
            spec = next(r["inputSchema"] for r in json.loads(baseline.read_bytes()) if r["name"] == tools[0].name)
            self.assertTrue(migration_schema.compare(spec, tools[0].inputSchema)["equal"])

    async def test_bottom_up_blind(self):
        job = await self.stage(depth=5)
        self.assertEqual(job["kind"], "hole")
        self.assertEqual(job["params"], dict(d=4, x=0, y=0, target="42", depth=5, offset=7))

    async def test_top_down_blind(self):
        job = await self.stage(type="blind", origin=[1, 2, 15], dir=[0, 0, -1], depth=4)
        self.assertEqual(job["params"], dict(d=4, x=1, y=2, target="42", depth=4, offset=0))

    async def test_through(self):
        job = await self.stage(type="through", through_length=14)
        self.assertEqual(job["params"]["depth"], 12)
        self.assertEqual(job["params"]["offset"], 0)

    async def test_counterbore_one_ticket(self):
        job = await self.stage(type="counterbore", origin=[0, 0, 15], dir=[0, 0, -1], cb_d=8, cb_depth=2)
        self.assertEqual(job["kind"], "counterbore")
        self.assertEqual(job["params"], dict(bore=4, outer=8, recess=2, depth=12, offset=0,
                                            x=0, y=0, target="42"))

    async def test_reject_before_staging(self):
        for change in (dict(target="last"), dict(target=None), dict(target="unknown"),
                       dict(origin=[0, 0, 9]), dict(origin=[9, 0, 3]), dict(dir=[1, 0, 0]),
                       dict(type="blind"), dict(type="through", depth=4), dict(through_length=8),
                       dict(type="countersink"), dict(type="counterbore", cb_d=6, cb_depth=2),
                       dict(depth=12), dict(d=-1)):
            with self.subTest(change=change), self.assertRaises((ValueError, ToolError)):
                await self.service.call_tool("nx_legacy_hole", self.base | change)
            self.assertFalse(task_journal.ticket().exists())

    async def test_stale_snapshot(self):
        self.measured["snapshot"] = "b" * 64
        with self.assertRaises((ValueError, ToolError)):
            await self.service.call_tool("nx_legacy_hole", self.base)
        self.runtime.invalidate.assert_called_once()
        self.assertFalse(task_journal.ticket().exists())

    def test_raw_coercions(self):
        for change in (dict(d=True), dict(depth="3"), dict(origin=[0, False, 3]),
                       dict(dir="[0,0,1]"), dict(d=1.23456789), dict(unexpected=4)):
            with self.assertRaises(ValueError):
                adapter.validate_inputs("nx_legacy_hole", self.base | change)
