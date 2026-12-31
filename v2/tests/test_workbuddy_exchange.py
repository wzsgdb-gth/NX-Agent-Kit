"""Exercise real export tickets in a disposable home, without NX."""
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
import workbuddy_exchange as exchange


class ExchangeTests(IsolatedAsyncioTestCase):
    def setUp(self):
        home = Path(gettempdir()).resolve() / ("nxak-export-" + uuid4().hex)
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
        exchange.register(SimpleNamespace(tracker=self.tracker), self.service, home)

    async def test_step_and_stl_review(self):
        for args, name, fmt in (
            ({"filename": "block"}, "block.step", "step"),
            ({"filename": "block.STP", "format": "step"}, "block.STP", "step"),
            ({"filename": "block", "format": "stl"}, "block.stl", "stl"),
            ({"filename": "block.stl", "format": "stl"}, "block.stl", "stl"),
        ):
            exchange.validate_inputs("nx_export", args)
            _, result = await self.service.call_tool("nx_export", args)
            self.assertEqual(result["state"], "pending_manual_review")
            ticket = json.loads(tasks.ticket().read_bytes())
            self.assertEqual(ticket["id"], result["task_id"])
            self.assertEqual(ticket["installation_id"], self.service.expected)
            self.assertEqual(ticket["bound_work"], dict(name=self.source.name,
                             binding=self.tracker.binding, id=self.tracker.work_id))
            snap = self.tracker.snapshot
            expected = (dict(op="workshop", kind="export_step", params=dict(path=name), snapshot=snap)
                        if fmt == "step" else dict(op="production", kind="stl",
                                                  params=dict(filename=name, snapshot=snap)))
            self.assertEqual(ticket["job"], expected)
            self.assertIsNone(tasks.bound_work.get())
            self.assertFalse((tasks.workspace() / name).exists())
            tasks.ticket().unlink()

    def test_raw_validation(self):
        for args in ({}, {"filename": 3}, {"filename": "ok", "format": None},
                     {"filename": "ok", "format": "iges"}, {"filename": "ok", "overwrite": True},
                     {"filename": "file.stl"}, {"filename": "file.step", "format": "stl"}):
            with self.assertRaises(ValueError):
                exchange.validate_inputs("nx_export", args)

    async def reject(self, fmt, filename="part"):
        with self.assertRaises((ValueError, ToolError)):
            await self.service.call_tool("nx_export", dict(filename=filename, format=fmt))
        self.assertFalse(tasks.ticket().exists())
        self.assertIsNone(tasks.bound_work.get())

    async def test_destination(self):
        for fmt in ("step", "stl"):
            existing = tasks.workspace() / ("used." + fmt)
            existing.write_bytes(b"original")
            self.addCleanup(existing.unlink)
            for name in ("", "CON", "a/b", "../block", r"C:\export", "used", "part.prt"):
                await self.reject(fmt, name)
            self.assertEqual(existing.read_bytes(), b"original")

    async def test_missing_or_stale_binding(self):
        for fmt in ("step", "stl"):
            for field, value in (("snapshot", None), ("snapshot", "bad"), ("work_id", None),
                                 ("installation", "wrong"), ("binding", None)):
                with patch.object(self.tracker, field, value):
                    await self.reject(fmt)
            with patch.object(self.service, "expected", "wrong"):
                await self.reject(fmt)
        self.source.write_bytes(b"changed")
        await self.reject("step")
        await self.reject("stl")
        self.source.unlink()
        self.tracker.binding = tasks.file_binding(dict(op="save", path=self.source.name))
        await self.reject("step")
        await self.reject("stl")
