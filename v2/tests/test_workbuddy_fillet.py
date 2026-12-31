"""Offline selection and review-ticket checks for nx_fillet."""
from contextlib import contextmanager
import json
from pathlib import Path
from tempfile import gettempdir
from types import SimpleNamespace
import unittest
from unittest.mock import patch
from uuid import uuid4

from mcp.server.fastmcp.exceptions import ToolError

import serve
import task_journal as tasks
import workbuddy_fillet as fillet
from workbuddy_runtime import resolve_selection


class FilletTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        root = Path(gettempdir()).resolve() / ("nxak-fillet-" + uuid4().hex)
        root.mkdir()
        self.addCleanup(root.rmdir)
        folder = root / ".nxak-v2"
        folder.mkdir()
        self.addCleanup(folder.rmdir)
        self.ticket = folder / "pending-task.json"
        self.addCleanup(self.ticket.unlink, missing_ok=True)
        self.enterContext(patch.object(Path, "home", return_value=root))
        self.stamp = "c" * 64
        self.work = dict(id=[44, "10"], name="test.prt", binding={"exists": False})
        self.app = SimpleNamespace(
            references={"first": "11", "second": "12"}, fillet_refs={},
            selection=([44, "10"], self.stamp), live_read=self.read,
            tracker=SimpleNamespace(work_id=[44, "10"], selected=self.selected),
            invalidate=self.invalidate)
        self.sequence = ["71", "72", "73"]
        self.edge_stamp = self.stamp
        self.current_pid = 44
        self.service = serve.StrictMenu("fillet_test")
        self.service.expected = serve.installation_id(root)
        fillet.register(self.app, self.service, root, resolve_selection)
        self.ranked = [dict(body_id="first", tag="73", index=2, length=20),
                       dict(body_id="second", tag="80", index=0, length=15),
                       dict(body_id="first", tag="71", index=0, length=10)]
        self.refs = self.refresh()

    def invalidate(self):
        self.app.fillet_refs.clear()
        self.app.selection = None

    def refresh(self):
        return [row["tag"] for row in fillet.remember_edges(self.app, self.ranked)]

    @contextmanager
    def selected(self):
        token = tasks.bound_work.set(self.work)
        try:
            yield
        finally:
            tasks.bound_work.reset(token)

    def read(self, method):
        if method == "nx_status":
            return dict(work_pid=self.current_pid, work_id="10")
        if method == "nx_measure":
            return dict(snapshot=self.stamp, part_id="10", bodies=[dict(id="11"), dict(id="12")])
        self.assertEqual(method, "nx_list_edges:11")
        return dict(body_id="11", snapshot=self.edge_stamp, partial=False,
                    edges=[dict(index=i, tag=n) for i, n in enumerate(self.sequence)])

    async def reject(self, args):
        with self.assertRaises((ValueError, ToolError)):
            await self.service.call_tool("nx_fillet", args)
        self.assertFalse(self.ticket.exists())

    async def test_rank_does_not_change_native_index(self):
        first, _, third = self.refs
        self.assertEqual(self.ranked[0]["tag"], "73")
        self.assertTrue(first.startswith("edge_"))
        _, receipt = await self.service.call_tool("nx_fillet", dict(edges=[first, third], r=1.25))
        self.assertEqual(receipt["state"], "pending_manual_review")
        self.assertFalse(receipt["model_modified"])
        data = json.loads(self.ticket.read_bytes())
        self.assertNotIn("approval", data)
        self.assertEqual(data["bound_work"], self.work)
        self.assertEqual(data["installation_id"], self.service.expected)
        self.assertEqual(data["job"], dict(op="solid", kind="blend", snapshot=self.stamp,
                                           params=dict(target="11", indices=[2, 0], size=1.25)))

    async def test_legacy_chamfer_checks_current_edges_and_size(self):
        first, other, last = self.refs
        for edges, size in (([first, other], 1), ([first, first], 1), (["73"], 1), ([first], 0)):
            with self.assertRaises((ValueError, ToolError)):
                await self.service.call_tool("nx_legacy_chamfer", dict(edges=edges, offset=size))
            self.assertFalse(self.ticket.exists())
        _, receipt = await self.service.call_tool("nx_legacy_chamfer", dict(edges=[first, last], offset=1))
        self.assertEqual(receipt["state"], "pending_manual_review")
        self.assertFalse(receipt["model_modified"])
        data = json.loads(self.ticket.read_bytes())
        self.assertEqual(data["bound_work"], self.work)
        self.assertEqual(data["job"], dict(op="solid", kind="chamfer", snapshot=self.stamp,
                                           params=dict(target="11", indices=[2, 0], size=1)))

    async def test_only_latest_visible_edges(self):
        new, = fillet.remember_edges(self.app, self.ranked[:1])
        self.assertEqual(set(self.app.fillet_refs), {new["tag"]})
        for ref in [*self.refs, "73", "2", "first"]:
            await self.reject(dict(edges=[ref], r=1))
        self.assertIn(new["tag"], self.app.fillet_refs)

    async def test_mixed_or_duplicate(self):
        for edges in (self.refs[:2], [self.refs[0]] * 2):
            await self.reject(dict(edges=edges, r=1))

    async def test_raw_validation(self):
        for edges in ([], [2], [False], [""], ["a"] * 2, [str(i) for i in range(33)]):
            with self.assertRaises(ValueError):
                fillet.validate_inputs("nx_fillet", dict(edges=edges, r=1))
            await self.reject(dict(edges=edges, r=1))
        for radius in (0, -2, 0.001, 100001, "1", True, float("inf"), float("nan")):
            with self.assertRaises(ValueError):
                fillet.validate_inputs("nx_fillet", dict(edges=self.refs[:1], r=radius))
            await self.reject(dict(edges=self.refs[:1], r=radius))
        await self.reject(dict(edges=self.refs[:1], r=1, snapshot=self.stamp))

    async def test_duplicate_listing_clears_previous(self):
        with self.assertRaises(ValueError):
            fillet.remember_edges(self.app, self.ranked + [self.ranked[0]])
        self.assertFalse(self.app.fillet_refs)

    async def test_edge_reordered_after_listing(self):
        self.sequence.reverse()
        await self.reject(dict(edges=self.refs[:1], r=1))
        self.assertIsNone(self.app.selection)

    async def test_measurement_changes(self):
        self.stamp = "d" * 64
        await self.reject(dict(edges=self.refs[:1], r=1))
        self.assertFalse(self.app.fillet_refs)

    async def test_edge_snapshot_changes(self):
        self.edge_stamp = "d" * 64
        await self.reject(dict(edges=self.refs[:1], r=1))
        self.assertFalse(self.app.fillet_refs)

    async def test_process_changed(self):
        self.current_pid = 45
        await self.reject(dict(edges=self.refs[:1], r=1))
        self.assertFalse(self.app.fillet_refs)

    async def test_installation_and_work_required(self):
        old = self.service.expected
        self.service.expected = "other"
        await self.reject(dict(edges=self.refs[:1], r=1))
        self.service.expected = old
        self.work = None
        await self.reject(dict(edges=self.refs[:1], r=1))
