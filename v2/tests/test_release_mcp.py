"""The legacy input menu must preserve V2 review, scoping and draft semantics."""
from contextlib import asynccontextmanager
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

import release_mcp
import task_journal as tasks
import serve
from engineering import installation_id

NAMES = set(("nx_check_body nx_close_part nx_create_part nx_create_sketch nx_export_step "
             "nx_extrude nx_finish_sketch nx_list_bodies nx_open_part nx_release "
             "nx_save_part nx_sketch_rectangle nx_status").split())


class Release(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.home = Path(self.enterContext(TemporaryDirectory())).resolve()
        self.root = self.home / "NX"
        self.root.mkdir()
        self.pending = self.home / ".nxak-v2/pending-task.json"
        self.part = self.pending.parent / "test-parts/input.prt"
        self.part.parent.mkdir(parents=True)
        self.part.write_bytes(b"fixture")

    def test_shared_roles_require_private_file_session(self):
        with self.assertRaises(ValueError):
            release_mcp.create(self.root, sketch_roles={})
        roles = {}
        app = release_mcp.create(self.root, file_session=True, sketch_roles=roles)
        self.assertIsInstance(app.file_session, release_mcp.FileSession)
        self.assertIn("sketch", roles)
        with self.assertRaises(ValueError):
            release_mcp.create(self.root, file_session=True, sketch_roles=roles)

    @asynccontextmanager
    async def client(self, *options):
        config = StdioServerParameters(
            command=sys.executable,
            args=["-I", "-B", release_mcp.__file__, "--root", str(self.root), *options],
            env=dict(HOME=str(self.home), USERPROFILE=str(self.home)),
        )
        async with stdio_client(config) as streams, ClientSession(*streams) as session:
            await session.initialize()
            yield session

    async def stage(self, client, name, **args):
        response = await client.call_tool(name, args)
        self.assertFalse(response.isError, response.content)
        result = response.structuredContent
        self.assertEqual(result["state"], "pending_manual_review")
        self.assertIs(result["model_modified"], False)
        record = json.loads(self.pending.read_bytes())
        self.assertEqual(record["id"], result["task_id"])
        self.assertEqual(record["installation_id"], installation_id(self.root))
        self.pending.unlink()  # Isolated temporary test queue only.
        return record

    async def test_input_drift(self):
        app = release_mcp.create(self.root)
        catalog = self.home / "observed.json"
        rows = [{"name": t.name, "inputSchema": t.inputSchema} for t in await app.list_tools()]
        catalog.write_text(json.dumps(rows))
        report = await release_mcp.check_inputs(app, catalog)
        self.assertTrue(report["inputs_match"])
        self.assertFalse(report["cutover_allowed"])
        rows = json.loads(catalog.read_bytes())
        close = next(t for t in rows if t["name"] == "nx_close_part")
        close["inputSchema"]["properties"]["save"]["default"] = False
        catalog.write_text(json.dumps(rows))
        report = await release_mcp.check_inputs(app, catalog)
        self.assertFalse(report["inputs_match"])
        self.assertEqual(report["changed"], ["nx_close_part"])
        catalog.write_text(json.dumps(list(NAMES)))
        self.assertFalse((await release_mcp.check_inputs(app, catalog))["inputs_match"])

    async def test_bindings(self):
        for args in (("../a.prt", None), ("input.prt", "a" * 64), (None, "invalid")):
            with self.assertRaises(ValueError):
                release_mcp.create(self.root, *args)
        self.assertFalse(self.pending.exists())

    async def test_unbound(self):
        async with self.client() as c:
            self.assertEqual({t.name for t in (await c.list_tools()).tools}, NAMES)
            for name, args in (
                ("nx_save_part", {}), ("nx_save_part", {"path": "input.prt"}),
                ("nx_close_part", {"save": False}), ("nx_export_step", {"path": "a.step"}),
                ("nx_create_part", {"path": "a.prt", "units": "inch"}),
                ("nx_open_part", {"path": "../input.prt"}),
                ("nx_create_sketch", {"plane": "XZ"}), ("nx_create_sketch", {"name": "s"}),
                ("nx_measure", {}),
            ):
                self.assertTrue((await c.call_tool(name, args)).isError, (name, args))
                self.assertFalse(self.pending.exists())
            new = await self.stage(c, "nx_create_part", path="a.prt")
            self.assertFalse(new["file_binding"]["exists"])
            opened = await self.stage(c, "nx_open_part", path="input.prt")
            self.assertTrue(opened["file_binding"]["exists"])

    async def test_bound_files(self):
        async with self.client("--part", "input.prt") as c:
            for args in ({}, {"save": True}, {"save": 0}, {"save": "false"}):
                self.assertTrue((await c.call_tool("nx_close_part", args)).isError, args)
                self.assertFalse(self.pending.exists())
            for tool, op, args in (("nx_save_part", "save", {}),
                                   ("nx_close_part", "close", {"save": False})):
                record = await self.stage(c, tool, **args)
                self.assertEqual(record["job"], dict(op=op, path="input.prt"))
            self.part.write_bytes(b"changed")
            for name, args in (("nx_save_part", {}), ("nx_close_part", {"save": False})):
                self.assertTrue((await c.call_tool(name, args)).isError)
                self.assertFalse(self.pending.exists())

    async def test_follow_file_completion(self):
        async with self.client("--file-session") as c, self.mock_home():
            self.assertTrue((await c.call_tool("nx_save_part", {})).isError)
            opened = await self.stage(c, "nx_open_part", path=self.part.name)
            self.assertTrue(opened["track_file"])
            self.assertTrue((await c.call_tool("nx_save_part", {})).isError)
            def complete(data, op):
                proof = dict(operation=op, installation_id=installation_id(self.root),
                             work_id=[123, "7"], snapshot="a" * 64,
                             binding=tasks.file_binding(dict(op="save", path=self.part.name)))
                receipt = tasks.receipt(data["id"])
                receipt.parent.mkdir(exist_ok=True)
                receipt.write_text(json.dumps(dict(state="completed", completed_file=proof)))
            complete(opened, "open")
            saved = await self.stage(c, "nx_save_part")
            self.assertEqual(saved["bound_work"]["id"], [123, "7"])
            self.part.write_bytes(b"saved data")
            complete(saved, "save")
            step = await self.stage(c, "nx_export_step", path="test.step")
            self.assertEqual(step["job"]["snapshot"], "a" * 64)
            self.assertEqual(step["bound_work"]["id"], [123, "7"])
            close = await self.stage(c, "nx_close_part")
            self.assertEqual(close["job"]["op"], "save_close")
            complete(close, "save_close")
            self.assertTrue((await c.call_tool("nx_save_part", {})).isError)

    @asynccontextmanager
    async def mock_home(self):
        with patch.object(Path, "home", return_value=self.home):
            yield

    async def test_stale_and_failed_receipts(self):
        async with self.client("--file-session", "--part", "input.prt") as c:
            data = await self.stage(c, "nx_close_part")
            receipt = self.pending.parent / "receipts" / (data["id"] + ".json")
            receipt.parent.mkdir()
            for state in ("failed", "review_or_execution", "completed"):
                receipt.write_text(json.dumps(dict(state=state)))
                self.assertTrue((await c.call_tool("nx_save_part", {})).isError)
                self.assertFalse(self.pending.exists())
            receipt.write_text(json.dumps(dict(state="cancelled")))
            self.part.write_bytes(b"changed")
            self.assertTrue((await c.call_tool("nx_close_part", {})).isError)
            self.assertFalse(self.pending.exists())

    async def test_export_selection(self):
        async with self.client("--snapshot", "a" * 64, "--only", "nx_export_step") as c:
            self.assertEqual([t.name for t in (await c.list_tools()).tools], ["nx_export_step"])
            self.assertTrue((await c.call_tool("nx_create_sketch", {})).isError)
            data = await self.stage(c, "nx_export_step", path="output.step")
            self.assertEqual(data["job"]["snapshot"], "a" * 64)
            self.assertFalse((self.part.parent / "output.step").exists())

    async def test_draft_retry(self):
        async with self.client() as c:
            draft = await c.call_tool("nx_create_sketch", {"name": None})
            key = dict(sketch_id=draft.structuredContent["sketch_id"])
            self.assertFalse((await c.call_tool("nx_sketch_rectangle", dict(
                key, corner1=dict(x=13, y=-4), corner2=dict(x=-7, y=8)
            ))).isError)
            self.assertFalse((await c.call_tool("nx_finish_sketch", key)).isError)
            args = dict(key, distance=5, reverse=True, start_offset=3)
            for bad in (dict(operation="subtract"), dict(target_body_id="1"),
                        dict(distance=True), dict(start_offset=-1), dict(reverse="false")):
                self.assertTrue((await c.call_tool("nx_extrude", dict(args, **bad))).isError)
                self.assertFalse(self.pending.exists())
            self.pending.write_bytes(b"busy")
            self.assertTrue((await c.call_tool("nx_extrude", args)).isError)
            self.assertEqual(self.pending.read_bytes(), b"busy")
            self.pending.unlink()
            job = (await self.stage(c, "nx_extrude", **args))["job"]
            self.assertEqual((job["distance"], job["offset"], job["reverse"]), (5, 3, True))
            self.assertTrue((await c.call_tool("nx_extrude", args)).isError)

    async def test_selected_listener(self):
        seen = []

        def query(path, name, expected):
            self.assertEqual(expected, installation_id(self.root))
            seen.append(name)
            return {"result": {"bodies": [{"id": "8", "volume_mm3": 20.0}]}}

        with patch("channel.query", query), patch.object(serve, "query", query):
            app = release_mcp.create(self.root)
            for name in ("nx_status", "nx_list_bodies", "nx_release"):
                await app.call_tool(name, {})
            _, report = await app.call_tool("nx_check_body", {"body_id": "8", "expected_volume": 20})
            self.assertTrue(report["within_tolerance"])
        self.assertEqual(seen, ["nx_status", "nx_list_bodies", "nx_release", "nx_measure"])
