"""Exercise real drawing tickets in a disposable home, without NX."""
import json
from pathlib import Path
from tempfile import gettempdir
from types import SimpleNamespace
from unittest import IsolatedAsyncioTestCase
from unittest.mock import patch
from uuid import uuid4

from mcp.server.fastmcp.exceptions import ToolError

import release_mcp
import serve
import task_journal as tasks
import workbuddy_drawing as drawing


class DrawingTests(IsolatedAsyncioTestCase):
    def setUp(self):
        home = Path(gettempdir()).resolve() / ("nxak-drawing-" + uuid4().hex)
        home.mkdir()
        self.addCleanup(home.rmdir)
        self.enterContext(patch.object(Path, "home", return_value=home))
        for directory in (tasks.ticket().parent, tasks.workspace()):
            directory.mkdir()
            self.addCleanup(directory.rmdir)
        self.addCleanup(tasks.ticket().unlink, missing_ok=True)
        self.source = tasks.workspace() / "block.prt"
        self.source.write_bytes(b"test file")
        self.addCleanup(self.source.unlink, missing_ok=True)
        self.service = serve.StrictMenu("test_exchange")
        self.service.expected = serve.installation_id(home)
        binding = tasks.file_binding(dict(op="save", path=self.source.name))
        self.tracker = release_mcp.FileSession(self.service.expected, self.source.name, binding)
        self.tracker.work_id = [24, "103"]
        self.tracker.snapshot = "a" * 64
        self.app = SimpleNamespace(tracker=self.tracker, live_read=self.live_read)
        self.data = {
            "nx_status": dict(connected=True, work_part=True, work_id="103", work_pid=24),
            "nx_list_drafting_views": dict(sheet_id="44"),
            "nx_list_drawing_sheets": dict(status="success", objects=[
                dict(id="45", part_id="103", kind="sheet", name="Other"),
                dict(id="44", part_id="103", kind="sheet", name="Here"),
            ]),
        }
        drawing.register_sheet(self.app, self.service, home)
        drawing.register_live(self.app, self.service, home)

    def live_read(self, method):
        return self.data[method]

    async def submit(self, name, args, job):
        drawing.validate_inputs(name, args)
        _, result = await self.service.call_tool(name, args)
        self.assertEqual(result["state"], "pending_manual_review")
        ticket = json.loads(tasks.ticket().read_bytes())
        self.assertEqual(ticket["id"], result["task_id"])
        self.assertEqual(ticket["installation_id"], self.service.expected)
        self.assertEqual(ticket["bound_work"], dict(name=self.source.name,
                         binding=self.tracker.binding, id=self.tracker.work_id))
        self.assertEqual(ticket["job"], job)
        self.assertIsNone(tasks.bound_work.get())
        tasks.ticket().unlink()

    async def reject(self, name, **args):
        with self.assertRaises((ValueError, ToolError)):
            await self.service.call_tool(name, args)
        self.assertFalse(tasks.ticket().exists())
        self.assertIsNone(tasks.bound_work.get())

    async def test_paper(self):
        self.data.clear()  # sheet creation does not require a listener
        defaults = dict(name="MCP_SHEET_1", size="A4", projection="first", scale=1.0, model_view="Top")
        for args in ({}, {"size": "A3"}, {"size": "A2"}, {"size": "A1"},
                     dict(name="Sample", size="A0", projection="third", scale=0.5, model_view="Left")):
            await self.submit("nx_create_drawing_sheet", args, dict(
                op="workshop", kind="sheet", params=defaults | args, snapshot=None))
        for args in (dict(size="A5"), dict(scale=0), dict(model_view="Unknown")):
            await self.reject("nx_create_drawing_sheet", **args)

    async def test_update_views(self):
        await self.reject("nx_update_views")
        info = self.data["nx_list_drafting_views"]
        info.update(views=[dict(id="55")], partial=False, snapshot="d"*64)
        await self.submit("nx_update_views", {}, dict(op="workshop", kind="refresh",
                         params=dict(sheet="44"), snapshot="d"*64))
        info["partial"] = True
        await self.reject("nx_update_views")

    async def test_current_sheet(self):
        sheet = dict(sheet="Here", sheet_id="44")
        await self.submit("nx_create_note", dict(text="Title|Line 2"), dict(
            op="production", kind="note", params=dict(lines=["Title", "Line 2"], x=20.0, y=20.0, **sheet)))
        await self.submit("nx_create_note", dict(text="A", pos_x=5, pos_y=8.5), dict(
            op="production", kind="note", params=dict(lines=["A"], x=5.0, y=8.5, **sheet)))
        for args in (dict(path="out"), dict(path="out.pdf", sheet_name="Here")):
            await self.submit("nx_export_pdf", args, dict(
                op="production", kind="pdf", params=dict(filename="out.pdf", **sheet)))
        self.assertFalse((tasks.workspace() / "out.pdf").exists())

    async def test_invalid_targets(self):
        existing = tasks.workspace() / "used.pdf"
        existing.write_bytes(b"original")
        self.addCleanup(existing.unlink)
        for name in ("", "CON", "used", "../test", "test.stp", "a/b.pdf"):
            await self.reject("nx_export_pdf", path=name)
        self.assertEqual(existing.read_bytes(), b"original")
        await self.reject("nx_export_pdf", path="out", sheet_name="Other")
        for text in ("", "bad||text", "a|b|c|d|e|f|g", "<mark>", "x" * 81):
            await self.reject("nx_create_note", text=text)

    async def test_listener_changes(self):
        for method, params in (("nx_status", {"work_pid": 25}), ("nx_status", {"work_id": "102"}),
                               ("nx_list_drafting_views", {"sheet_id": None}),
                               ("nx_list_drawing_sheets", {"status": "partial"}),
                               ("nx_list_drawing_sheets", {"objects": []})):
            with patch.dict(self.data[method], params):
                await self.reject("nx_create_note", text="Test")
                await self.reject("nx_export_pdf", path="out")
        with patch.object(self.app, "live_read", side_effect=[
            self.data["nx_status"], {"sheet_id": "44"}, self.data["nx_list_drawing_sheets"], {"sheet_id": "45"}
        ]):
            await self.reject("nx_export_pdf", path="out")

    async def test_file_session(self):
        for field, value in (("work_id", None), ("installation", "other"), ("binding", None)):
            with patch.object(self.tracker, field, value):
                await self.reject("nx_create_drawing_sheet")
                await self.reject("nx_create_note", text="Test")
                await self.reject("nx_export_pdf", path="out")
        self.source.write_bytes(b"modified")
        await self.reject("nx_create_drawing_sheet")

    def test_raw_inputs(self):
        for name, args in (("nx_create_drawing_sheet", {"scale": True}),
                           ("nx_create_note", {"text": 3}), ("nx_create_note", {"text": "X", "pos_x": "20"}),
                           ("nx_export_pdf", {"path": "test", "sheet_name": None}),
                           ("nx_export_pdf", {"path": "test", "overwrite": True})):
            with self.assertRaises(ValueError):
                drawing.validate_inputs(name, args)
