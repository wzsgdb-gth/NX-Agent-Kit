"""Exercise one-face shell requests through isolated review tickets. No NX."""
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
from workbuddy_selection import remember_faces
import workbuddy_shell as shell


class ShellTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        home = Path(gettempdir()).resolve() / ("nxak-shell-" + uuid4().hex)
        home.mkdir()
        self.addCleanup(home.rmdir)
        directory = home / ".nxak-v2"
        directory.mkdir()
        self.addCleanup(directory.rmdir)
        self.ticket = directory / "pending-task.json"
        self.addCleanup(self.ticket.unlink, missing_ok=True)
        self.enterContext(patch.object(Path, "home", return_value=home))
        self.work = dict(name="fixture.prt", id=[31, "17"], binding={"exists": False})
        self.stamp = "d" * 64
        self.target = "52"
        self.faces = ["61", "62", "63"]
        self.app = SimpleNamespace(
            selection=([31, "17"], self.stamp), references={"first": "52", "second": "53"},
            face_refs={}, invalidate=self.invalidate)
        self.service = serve.StrictMenu("test_shell")
        self.service.expected = serve.installation_id(home)
        self.resolved = []
        shell.register(self.app, self.service, home, self.resolve_faces)
        self.request = dict(body_id="first", thickness=1, remove_face_index=1)
        self.listed = self.list_faces("first")

    def list_faces(self, body):
        rows = [dict(index=i, tag=value) for i, value in enumerate(self.faces)]
        return remember_faces(self.app, body, dict(snapshot=self.stamp, faces=rows))["faces"]

    def invalidate(self):
        self.app.face_refs.clear()
        self.app.selection = None

    @contextmanager
    def resolve_faces(self, keys):
        key, = keys
        self.resolved.append(key)
        _, _, index, _ = self.app.face_refs[key]
        token = tasks.bound_work.set(self.work)
        try:
            yield self.target, self.stamp, [self.faces[index]]
        finally:
            tasks.bound_work.reset(token)

    async def reject(self, raw=False, **kwargs):
        payload = dict(self.request, **kwargs)
        if raw:
            with self.assertRaises(ValueError):
                shell.validate_inputs(shell.SHELL, payload)
        with self.assertRaises((ValueError, ToolError)):
            await self.service.call_tool(shell.SHELL, payload)
        self.assertFalse(self.ticket.exists())

    async def test_stage_default_inward(self):
        _, result = await self.service.call_tool(shell.SHELL, self.request)
        self.assertEqual(self.resolved, [self.listed[1]["tag"]])
        self.assertEqual(result["state"], "pending_manual_review")
        self.assertFalse(result["model_modified"])
        data = json.loads(self.ticket.read_bytes())
        self.assertNotIn("approval", data)
        self.assertEqual(data["id"], result["task_id"])
        self.assertEqual(data["installation_id"], self.service.expected)
        self.assertEqual(data["bound_work"], self.work)
        self.assertEqual(data["job"], dict(op="workshop", kind="shell", snapshot=self.stamp,
                                          params=dict(target="52", thickness=1, index=1)))
        self.assertIsNone(tasks.bound_work.get())

    async def test_index_zero_and_refreshed_list(self):
        current = self.list_faces("first")
        await self.service.call_tool(shell.SHELL, dict(self.request, remove_face_index=0, inward=True))
        self.assertEqual(self.resolved, [current[0]["tag"]])
        self.assertNotEqual(self.resolved, [self.listed[0]["tag"]])

    async def test_current_list_and_body_only(self):
        await self.reject(body_id="52")
        await self.reject(body_id="second")
        await self.reject(remove_face_index=3)
        self.list_faces("second")
        await self.reject()
        self.app.face_refs.clear()
        await self.reject()
        self.assertFalse(self.resolved)

    async def test_ambiguous_index(self):
        self.app.face_refs[99] = ("first", self.stamp, 1, "64")
        await self.reject()
        self.assertFalse(self.resolved)

    async def test_face_reordered(self):
        self.faces[1] = "91"
        await self.reject()
        self.assertFalse(self.app.face_refs)

    async def test_changed_snapshot(self):
        self.stamp = "e" * 64
        await self.reject()
        self.assertIsNone(self.app.selection)

    async def test_wrong_target(self):
        self.target = "53"
        await self.reject()
        self.assertFalse(self.app.face_refs)

    async def test_required_binding(self):
        original = self.service.expected
        self.service.expected = "other"
        await self.reject()
        self.service.expected = original
        self.work = None
        await self.reject()

    async def test_strict_inputs(self):
        for field, values in (
            ("inward", [False, 1, "true", None]),
            ("body_id", [" ", 52]),
            ("thickness", [True, 0, 0.001, 0.01, "2", float("inf"), float("nan"), 100001]),
            ("remove_face_index", [-1, 80, 1.0, True, "0", self.listed[0]["tag"]]),
        ):
            for value in values:
                await self.reject(raw=True, **{field: value})
        await self.reject(raw=True, snapshot=self.stamp)
        self.assertFalse(self.resolved)
