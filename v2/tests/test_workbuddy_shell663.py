"""Use a private ticket and simulated measured topology. Never start NX."""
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
import workbuddy_shell663 as shell


class DirectionalShell(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        home = Path(self.enterContext(TemporaryDirectory())).resolve()
        self.enterContext(patch.object(Path, "home", return_value=home))
        self.service = serve.StrictMenu("shell663")
        self.service.expected = serve.installation_id(home)
        work = [123, "fixture"]
        stamp = "a" * 64
        self.stock = dict(id="42", bounds_mm=[1, 2, 3, 21, 14, 8], face_count=6, edge_count=12)
        self.faces = dict(body_id="42", partial=False, snapshot=stamp,
                          faces=[dict(index=i, tag=str(100+i), edges=4) for i in range(6)])
        self.report = dict(partial=False, snapshot=stamp, matches=[dict(index=2, tag="102", position_mm=8)])
        self.methods = {"nx_status": dict(work_pid=123, work_id="fixture"),
                        "nx_measure": dict(part_id="fixture", snapshot=stamp, bodies=[self.stock]),
                        "nx_list_faces:42": self.faces}

        def read(method):
            if method.startswith("query:"):
                self.criteria = json.loads(method[6:])
                return self.report
            return self.methods[method]

        @contextmanager
        def selected():
            token = tasks.bound_work.set(dict(name="fixture.prt", id=work))
            try:
                yield
            finally:
                tasks.bound_work.reset(token)

        self.app = SimpleNamespace(selection=(work, stamp), references={"selected": "42"},
                                   tracker=SimpleNamespace(selected=selected, work_id=work),
                                   live_read=read, invalidate=Mock())
        shell.register(self.service, home, self.app)
        self.params = dict(thickness=1, body="selected", remove=["top"])

    async def test_schema(self):
        tool, = await self.service.list_tools()
        self.assertEqual(tool.name, "nx_legacy_shell")
        catalog = Path(__file__).resolve().parents[2] / "docs/tools.json"
        if catalog.is_file():
            schema, = [r["inputSchema"] for r in json.loads(catalog.read_bytes()) if r["name"] == tool.name]
            self.assertTrue(migration_schema.compare(schema, tool.inputSchema)["equal"])

    async def stage(self, side, axis, position):
        self.report["matches"][0]["position_mm"] = position
        _, result = await self.service.call_tool(shell.NAME, self.params | dict(remove=[side]))
        self.assertEqual(self.criteria, dict(op="topology", id="42", kind="face", axis=axis,
                                             position=position, tolerance=0.001, length=None))
        self.assertEqual(result["state"], "pending_manual_review")
        self.assertFalse(result["model_modified"])
        ticket = json.loads(tasks.ticket().read_bytes())
        self.assertNotIn("approval", ticket)
        self.assertEqual(ticket["bound_work"]["id"], [123, "fixture"])
        self.assertEqual(ticket["job"], dict(op="workshop", kind="shell", snapshot="a"*64,
                                             params=dict(target="42", thickness=1, index=2)))

    async def test_top(self):
        await self.stage("top", "z", 8)

    async def test_bottom(self):
        await self.stage("bottom", "z", 3)

    async def test_left(self):
        await self.stage("left", "x", 1)

    async def test_right(self):
        await self.stage("right", "x", 21)

    async def reject(self, **changes):
        with self.assertRaises((ValueError, ToolError)):
            await self.service.call_tool(shell.NAME, self.params | changes)
        self.assertFalse(tasks.ticket().exists())

    async def test_unsupported_arguments(self):
        for change in (dict(body="42"), dict(body=None), dict(remove=None), dict(remove=[]),
                       dict(remove=["top", "bottom"]), dict(remove=["front"]), dict(tolerance=0.02),
                       dict(thickness=0.01), dict(thickness=5), dict(thickness=3, remove=["left"])):
            with self.subTest(change=change):
                await self.reject(**change)

    def test_raw_coercion(self):
        for change in (dict(remove='["top"]'), dict(thickness=True), dict(thickness="1"), dict(extra=0)):
            with self.assertRaises(ValueError):
                shell.validate_inputs(shell.NAME, self.params | change)

    async def test_stale_body_and_faces(self):
        for source in (self.methods["nx_measure"], self.faces, self.report):
            with patch.dict(source, snapshot="b" * 64):
                await self.reject()
        self.assertEqual(self.app.invalidate.call_count, 3)

    async def test_wrong_face_or_ambiguous_selection(self):
        match, = self.report["matches"]
        for change in (dict(matches=[]), dict(matches=[match, match]), dict(partial=True),
                       dict(matches=[match | dict(index=1)]), dict(matches=[match | dict(position_mm=3)])):
            with patch.dict(self.report, **change):
                await self.reject()
        with patch.dict(self.faces, partial=True):
            await self.reject()
        with patch.dict(self.stock, face_count=7):
            await self.reject()
        with patch.dict(self.methods["nx_status"], work_pid=124):
            await self.reject()
