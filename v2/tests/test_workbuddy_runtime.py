"""No live listener, NX execution or Windows GUI interaction in this suite."""
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

import workbuddy_runtime as rt


class WorkBuddyRuntime(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.home = Path(self.enterContext(TemporaryDirectory())).resolve()
        self.root = self.home / "NX"
        self.root.mkdir()
        self.enterContext(patch.object(Path, "home", return_value=self.home))
        self.query = self.enterContext(patch.object(rt.serve, "query", side_effect=FileNotFoundError))
        self.pin = self.enterContext(patch.object(rt, "runner_pin", return_value="a" * 64))
        self.gui = self.enterContext(patch.object(rt, "gui_available", return_value=True))
        self.scan = self.enterContext(patch.object(rt.windows, "scan"))
        self.confirm = self.enterContext(patch.object(rt.windows, "confirm", return_value=False))

    async def call(self, app, name, **args):
        _, data = await app.call_tool(name, args)
        return data

    async def test_offline_stdio(self):
        config = StdioServerParameters(
            command=sys.executable,
            args=["-I", "-B", rt.__file__, "--root", str(self.root)],
            env={"HOME": str(self.home), "USERPROFILE": str(self.home)},
            cwd=self.home,
        )
        async with stdio_client(config) as streams, ClientSession(*streams) as client:
            await client.initialize()
            base = {"nx_status", "nx_toolbox", "nx_background_status", "nx_background_result"}
            self.assertEqual({t.name for t in (await client.list_tools()).tools}, base)
            data = (await client.call_tool("nx_toolbox", {})).structuredContent
            self.assertEqual(data["visible"], sorted(base))
            self.assertEqual(set(data["hidden"]), rt.NAMES - base)
            self.assertEqual(data["state"], "offline")
            self.assertIsNone(data["work_part"])
            self.assertFalse((await client.call_tool("nx_status", {})).structuredContent["connected"])
            self.assertTrue((await client.call_tool(rt.SUBMIT, {})).isError)
            self.assertTrue((await client.call_tool(rt.CANCEL, {})).isError)

    async def test_discovery_and_listener(self):
        app = rt.create(self.root, background=True, gui=True)
        catalog = {t.name: t.inputSchema for t in await app.list_tools()}
        self.assertEqual(catalog.keys(), rt.NAMES)
        self.assertEqual(catalog[rt.CANCEL]["properties"], {})
        dims = catalog[rt.SUBMIT]["properties"]
        self.assertEqual({k: v["default"] for k, v in dims.items()},
                         dict(length=40, width=30, height=20))
        self.query.side_effect = None
        self.query.return_value = {"result": {"connected": True, "work_part": False}}
        self.assertTrue((await self.call(app, "nx_status"))["connected"])
        self.query.assert_called_once_with(rt.serve.state_path("default"), "nx_status",
                                           rt.serve.installation_id(self.root))
        self.query.return_value = {"result": {"work_part": True, "collections_present": {}}}
        report = await self.call(app, "nx_toolbox")
        self.assertEqual(report["visible"], sorted(rt.NAMES))
        self.assertIs(report["work_part"], True)
        self.assertFalse(report["execution_verified"])
        self.query.return_value = {"error": "unavailable"}
        self.assertEqual((await self.call(app, "nx_status"))["state"], "offline")
        self.pin.return_value = "b" * 64
        self.gui.return_value = False
        self.assertEqual(set((await self.call(app, "nx_toolbox"))["hidden"]),
                         {rt.OBSERVE, rt.CANCEL, rt.SUBMIT})
        with self.assertRaises(ValueError):
            await app.call_tool(rt.SUBMIT, {})

    async def test_no_new_powers_or_numeric_coercion(self):
        app = rt.create(self.root, background=True, gui=True)
        for name, args in ((rt.SUBMIT, {"params": {}}), (rt.SUBMIT, {"length": False}),
                           (rt.SUBMIT, {"height": "12"}), ("nx_background_inspect", {}),
                           (rt.CANCEL, {"dialog_token": "x"})):
            with self.assertRaises(ValueError):
                await app.call_tool(name, args)
        with self.assertRaisesRegex(Exception, "invalid block dimensions"):
            await app.call_tool(rt.SUBMIT, {"width": 10001})
        rt.serve.restrict(app, ["nx_toolbox", rt.CANCEL])
        self.assertEqual((await self.call(app, "nx_toolbox"))["visible"], ["nx_toolbox"])
        self.scan.assert_not_called()

    async def test_submit_and_receipt(self):
        fake = self.root / "NXBIN" / "run_journal.exe"
        fake.parent.mkdir()
        fake.write_bytes(b"not executable")
        app = rt.create(self.root, background=True)
        with (patch.object(rt.bg, "runner", return_value=fake),
              patch.object(rt.bg, "runner_binding", return_value="a" * 64),
              patch.object(rt.bg.sys, "platform", "win32"),
              patch.object(rt.bg.subprocess, "CREATE_NO_WINDOW", 0, create=True),
              patch.object(rt.bg.subprocess, "Popen") as spawn):
            submitted = await self.call(app, rt.SUBMIT)
            spawn.assert_called_once()
        key = submitted["task_id"]
        job = rt.bg.folder(key)
        self.assertEqual(submitted["status"], "queued")
        self.assertEqual(json.loads((job / "request.json").read_bytes()), dict(l=40, w=30, h=20))
        self.assertEqual((await self.call(app, "nx_background_status", task_id=key))["status"], "queued")
        result = await self.call(app, "nx_background_result", task_id=key)
        self.assertIsNone(result["result"])
        request = json.loads((job / "request.json").read_bytes())
        (job / "block.prt").write_bytes(b"sample")
        (job / "saved.json").write_text(json.dumps(dict(request=request)))
        rt.bg.write(job, "completed", shape="box", dimensions_mm=request,
                    artifact_sha256=rt.bg.artifact(job, "block.prt"))
        done = await self.call(app, "nx_background_result", task_id=key)
        self.assertEqual(done["result"]["artifact_integrity"], "matched")
        self.assertFalse(done["reopened_verified"])
        (job / "block.prt").write_bytes(b"changed")
        with self.assertRaisesRegex(Exception, "artifact changed"):
            await app.call_tool("nx_background_result", {"task_id": key})

    async def test_dialog_session_and_one_shot(self):
        app = rt.create(self.root, gui=True)
        ctx = SimpleNamespace(session=object())
        self.enterContext(patch.object(app, "get_context", return_value=ctx))
        candidate = (22, 8, 1234, 12, 11, 10)
        self.scan.return_value = ([(22, 8, 1234, True)], candidate)
        observed = await self.call(app, rt.OBSERVE)
        self.assertTrue(observed["cancel_ready"])
        self.assertNotIn("dialog_token", observed)
        ctx.session = object()
        with self.assertRaisesRegex(Exception, "same|this session"):
            await app.call_tool(rt.CANCEL, {})
        self.confirm.assert_not_called()
        await self.call(app, rt.OBSERVE)
        self.assertEqual((await self.call(app, rt.CANCEL))["state"], "declined")
        with self.assertRaisesRegex(Exception, "this session"):
            await app.call_tool(rt.CANCEL, {})
        self.confirm.assert_called_once()
        await self.call(app, rt.OBSERVE)
        self.scan.return_value = ([], None)
        with self.assertRaisesRegex(Exception, "dialog changed"):
            await app.call_tool(rt.CANCEL, {})
        self.confirm.assert_called_once()

    async def test_dialog_expiry_and_failed_observation(self):
        app = rt.create(self.root, gui=True)
        context = SimpleNamespace(session=object())
        self.enterContext(patch.object(app, "get_context", return_value=context))
        self.scan.return_value = ([(22, 8, 1234, True)], (22, 8, 1234, 12, 11, 10))
        clock = SimpleNamespace(monotonic=lambda: 10)
        with patch.object(rt.windows, "time", clock):
            await self.call(app, rt.OBSERVE)
            clock.monotonic = lambda: 41
            with self.assertRaisesRegex(Exception, "foreground"):
                await app.call_tool(rt.CANCEL, {})
        await self.call(app, rt.OBSERVE)
        self.scan.side_effect = RuntimeError("scan failed")
        with self.assertRaisesRegex(Exception, "scan failed"):
            await app.call_tool(rt.OBSERVE, {})
        with self.assertRaisesRegex(Exception, "this session"):
            await app.call_tool(rt.CANCEL, {})
        self.confirm.assert_not_called()
