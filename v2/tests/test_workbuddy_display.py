"""Private display tickets only. Never start NX or approve a task."""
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
import workbuddy_display as display


class DisplayTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        home = Path(gettempdir()).resolve() / ("nxak-display-" + uuid4().hex)
        home.mkdir()
        self.addCleanup(home.rmdir)
        folder = home / ".nxak-v2"
        folder.mkdir()
        self.addCleanup(folder.rmdir)
        self.ticket = folder / "pending-task.json"
        self.addCleanup(self.ticket.unlink, missing_ok=True)
        self.enterContext(patch.object(Path, "home", return_value=home))
        self.service = serve.StrictMenu("test_display")
        self.service.expected = serve.installation_id(home)
        self.work = dict(id=[123, "10"], name="fixture.prt", binding={"exists": False})
        self.snapshot = "e" * 64
        self.single = True
        self.mapping = {901: "41", 902: "42"}
        display.register(self.service, home, self.body, self.faces, self.bound)

    @contextmanager
    def bound(self):
        token = tasks.bound_work.set(self.work)
        try:
            yield
        finally:
            tasks.bound_work.reset(token)

    @contextmanager
    def body(self, ref):
        if ref != "current" and not (ref == "" and self.single):
            raise ValueError("unknown body or ambiguous fallback")
        with self.bound():
            yield "11", self.snapshot, [0, 0, 0, 1, 2, 3]

    @contextmanager
    def faces(self, refs):
        if not set(refs) <= self.mapping.keys():
            raise ValueError("unlisted face")
        with self.bound():
            yield "11", self.snapshot, [self.mapping[ref] for ref in refs]

    async def stage(self, name, kind, expected, **args):
        display.validate_inputs(name, args)
        _, reply = await self.service.call_tool(name, args)
        data = json.loads(self.ticket.read_bytes())
        self.assertEqual(reply["state"], "pending_manual_review")
        self.assertFalse(reply["model_modified"])
        self.assertEqual(reply["task_id"], data["id"])
        self.assertEqual(data["installation_id"], self.service.expected)
        self.assertEqual(data["bound_work"], self.work)
        self.assertIsNone(tasks.bound_work.get())
        self.assertNotIn("approval", data)
        self.assertEqual(data["job"], dict(op="workshop", kind=kind, params=expected,
                                          snapshot=None if kind == "view" else self.snapshot))
        self.ticket.unlink()

    async def reject(self, name, raw=True, **args):
        if raw:
            with self.assertRaises(ValueError, msg=str(args)):
                display.validate_inputs(name, args)
        with self.assertRaises((ToolError, ValueError), msg=str(args)):
            await self.service.call_tool(name, args)
        self.assertFalse(self.ticket.exists())

    async def test_menu(self):
        menu = {tool.name: tool.inputSchema for tool in await self.service.list_tools()}
        self.assertEqual(menu.keys(), display.NAMES)
        for name, (required, optional) in display.FIELDS.items():
            self.assertEqual(set(menu[name].get("required", [])), required)
            self.assertEqual(menu[name]["properties"].keys(), required | optional)
        self.assertEqual(menu["nx_view"]["properties"]["action"]["default"], "orient")

    async def test_body_selection(self):
        await self.stage("nx_set_color", "color", dict(target="11", color=1), color=1)
        self.single = False
        await self.reject("nx_set_color", raw=False, color=2)
        await self.reject("nx_set_color", raw=False, color=2, body_id="stale")
        for fallback in (True, False):
            await self.stage("nx_set_color", "color", dict(target="11", color=216),
                             color=216, body_id="current", all_bodies=fallback)

    async def test_palette_and_scope_rejections(self):
        for color in (True, 1.0, "1", 0, 217):
            await self.reject("nx_set_color", color=color)
            await self.reject("nx_set_face_color", color=color, face_tags=[901])
        for options in (dict(all_faces=False), dict(all_faces=1), dict(all_bodies=1),
                        dict(all_bodies=False), dict(body_id=" "), dict(body_id=None),
                        dict(snapshot=self.snapshot), dict(body_id="current", all_faces=False)):
            await self.reject("nx_set_color", color=20, **options)

    async def test_resolved_faces(self):
        await self.stage("nx_set_face_color", "face_color",
                         dict(color=30, target="11", faces=["42", "41"]),
                         color=30, face_tags=[902, 901])
        await self.reject("nx_set_face_color", raw=False, color=1, face_tags=[41])
        self.mapping[902] = "41"
        await self.reject("nx_set_face_color", raw=False, color=1, face_tags=[901, 902])

    async def test_bad_face_lists(self):
        for refs in ([], [901, 901], [True], [-1], [0], [9.1], ["901"], list(range(1, 34))):
            await self.reject("nx_set_face_color", color=1, face_tags=refs)
        await self.reject("nx_set_face_color", color=1, face_tags=[901], body_id="current")

    async def test_views(self):
        await self.stage("nx_view", "view", dict(orient="iso"))
        await self.stage("nx_view", "view", dict(orient="fit"), action="fit")
        for orient in ("iso", "front", "top", "bottom", "left", "right", "back"):
            await self.stage("nx_view", "view", dict(orient=orient), orient=orient, fit=True)

    async def test_unsupported_view_options(self):
        for args in (dict(action="zoom"), dict(action="fit", orient="iso"), dict(fit=False),
                     dict(fit=1), dict(fraction=0.65), dict(scale=1), dict(action="fit", fraction=0),
                     dict(orient="other"), dict(angle=45)):
            await self.reject("nx_view", **args)

    async def test_wrong_binding(self):
        self.snapshot = "invalid"
        await self.reject("nx_set_face_color", raw=False, color=2, face_tags=[901])
        self.work = None
        await self.reject("nx_view", raw=False)
        self.work = dict(name="fixture.prt")
        self.service.expected = "other-installation"
        await self.reject("nx_view", raw=False)
