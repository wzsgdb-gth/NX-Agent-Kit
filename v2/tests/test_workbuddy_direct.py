"""Direct operation tickets in a disposable home, without NX or approval."""
from contextlib import contextmanager
import json
from pathlib import Path
from tempfile import gettempdir
import unittest
from unittest.mock import patch
from uuid import uuid4

from mcp.server.fastmcp.exceptions import ToolError

import serve
import task_journal as tasks
import workbuddy_direct as direct


class DirectTest(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        home = Path(gettempdir()).resolve() / ("nxak-direct-" + uuid4().hex)
        home.mkdir()
        self.addCleanup(home.rmdir)
        directory = home / ".nxak-v2"
        directory.mkdir()
        self.addCleanup(directory.rmdir)
        self.path = directory / "pending-task.json"
        self.addCleanup(self.path.unlink, missing_ok=True)
        self.enterContext(patch.object(Path, "home", return_value=home))
        self.work = dict(name="fixture.prt", id=[321, "12"],
                         binding=tasks.file_binding(dict(op="save", path="fixture.prt")))
        self.server = serve.StrictMenu("direct_test")
        self.server.expected = serve.installation_id(home)
        self.snapshot = "c" * 64
        self.faces = {901 + i: str(41 + i) for i in range(16)}
        self.bodies = {801: "14", 802: "15"}
        direct.register(self.server, home, self.resolve_faces, self.resolve_bodies)
        self.move = dict(face_tags=[902, 901], from_point=[1, 2, 3], to_point=[-4, 2, 3.5])

    @contextmanager
    def binding(self):
        token = tasks.bound_work.set(self.work)
        try:
            yield
        finally:
            tasks.bound_work.reset(token)

    @contextmanager
    def resolve_faces(self, refs):
        if not set(refs) <= self.faces.keys():
            raise ValueError("stale face")
        with self.binding():
            yield "14", self.snapshot, [self.faces[r] for r in refs]

    @contextmanager
    def resolve_bodies(self, refs):
        if not set(refs) <= self.bodies.keys() or len(self.bodies) <= len(refs):
            raise ValueError("stale or last solid")
        with self.binding():
            yield [self.bodies[r] for r in refs], self.snapshot

    async def stage(self, name, args, kind, expected):
        direct.validate_inputs(name, args)
        _, result = await self.server.call_tool(name, args)
        data = json.loads(self.path.read_bytes())
        self.assertEqual(result["task_id"], data["id"])
        self.assertEqual(result["state"], "pending_manual_review")
        self.assertFalse(result["model_modified"])
        self.assertNotIn("approval", data)
        self.assertEqual(data["bound_work"], self.work)
        self.assertEqual(data["installation_id"], self.server.expected)
        self.assertEqual(data["job"], dict(op="engineering", kind=kind, params=expected,
                                          snapshot=self.snapshot))
        self.assertIsNone(tasks.bound_work.get())
        self.assertIsNone(tasks.bound_installation.get())

    async def reject(self, name, args, raw=True):
        if raw:
            with self.assertRaises(ValueError, msg=str(args)):
                direct.validate_inputs(name, args)
        with self.assertRaises((ValueError, ToolError), msg=str(args)):
            await self.server.call_tool(name, args)
        self.assertFalse(self.path.exists())

    async def test_menu(self):
        tools = {item.name: item.inputSchema for item in await self.server.list_tools()}
        self.assertEqual(tools.keys(), direct.NAMES)
        self.assertEqual(set(tools["nx_move_face"]["required"]), self.move.keys())
        self.assertIs(tools["nx_delete_face"]["properties"]["heal"]["default"], True)
        self.assertEqual(tools["nx_delete_body"]["required"], ["body_tags"])

    async def test_deletion_with_heal(self):
        await self.stage("nx_delete_face", {"face_tags": [902, 901]}, "delete_face",
                         dict(target="14", faces=["42", "41"]))

    async def test_move(self):
        await self.stage("nx_move_face", self.move, "move",
                         dict(target="14", faces=["42", "41"], start=[1, 2, 3], end=[-4, 2, 3.5]))

    async def test_body_and_pending_collision(self):
        await self.stage("nx_delete_body", dict(body_tags=[802]), "delete_body", dict(target="15"))
        before = self.path.read_bytes()
        with self.assertRaises(ToolError):
            await self.server.call_tool("nx_move_face", self.move)
        self.assertEqual(self.path.read_bytes(), before)

    async def test_faces_and_heal(self):
        for bad in (False, 0, 1, "true", None):
            await self.reject("nx_delete_face", dict(face_tags=[901], heal=bad))
        for refs in ([], [901, 901], ["901"], [True], [2**53], [0], list(self.faces)[:9]):
            await self.reject("nx_delete_face", dict(face_tags=refs))
        for extras in (dict(snapshot=self.snapshot), dict(body_id="14"), dict(approval=True)):
            await self.reject("nx_delete_face", dict(face_tags=[901], **extras))
        await self.reject("nx_move_face", dict(self.move, face_tags=list(range(1, 18))))

    async def test_translation_requires_two_finite_xyz_points(self):
        for invalid in ([1, 2], [1, 2, 3, 4], [False, 0, 2], ["1", 0, 0], [0, float("nan"), 0],
                        [1, 2, 3], [1, 2, 3.00001], [100001, 0, 0]):
            await self.reject("nx_move_face", dict(self.move, to_point=invalid))
        await self.reject("nx_move_face", dict(self.move, extra=1))

    async def test_unknown_and_last_solid(self):
        for refs in ([], [801, 802], [801, 801], [801.0], [False]):
            await self.reject("nx_delete_body", dict(body_tags=refs))
        await self.reject("nx_delete_body", dict(body_tags=[14]), raw=False)
        self.bodies.pop(802)
        await self.reject("nx_delete_body", dict(body_tags=[801]), raw=False)

    async def test_snapshot_and_selection(self):
        await self.reject("nx_delete_face", dict(face_tags=[41]), raw=False)
        self.faces[901] = "42"
        await self.reject("nx_move_face", self.move, raw=False)
        self.faces[901] = "14"
        await self.reject("nx_delete_face", dict(face_tags=[901]), raw=False)
        for invalid in (None, "missing", "z" * 64):
            self.snapshot = invalid
            await self.reject("nx_delete_body", dict(body_tags=[801]), raw=False)

    async def test_work_and_installation_binding(self):
        original = self.work
        for wrong in (None, {}, dict(original, binding={}), dict(original, id=None),
                      dict(original, id=[0, "12"]), dict(original, id=[321, "stale"])):
            self.work = wrong
            await self.reject("nx_move_face", self.move, raw=False)
        self.work = original
        self.server.expected = "different"
        await self.reject("nx_delete_body", dict(body_tags=[802]), raw=False)
