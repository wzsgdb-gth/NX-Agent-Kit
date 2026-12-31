"""Original design inputs survive preview, both MCP routes and journal receipts."""
import asyncio
import math
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from threading import Lock
from unittest import TestCase
from unittest.mock import Mock, patch

import background as bg
import background_batch as batch
import background_journal as journal
import model_route68 as route
from serve import StrictMenu


def request(width=30):
    return dict(shape="parametric", params=dict(
        variables=dict(width=width),
        derived=dict(mid=["div", "$width", 2]),
        constraints=[["lt", 4, "$width"]],
        steps=[dict(op="box", l=40, w="$width", h=10),
               dict(op="hole", x=20, y="$mid", d=4, top=10, depth=10, through=True)],
        expected_mm3=["sub", ["mul", 400, "$width"], ["mul", 40, "$pi"]]))


class ParametricRoutes(TestCase):
    def setUp(self):
        home = Path(self.enterContext(TemporaryDirectory())).resolve()
        self.enterContext(patch.object(bg, "job_home", return_value=home))
        self.enterContext(patch.object(bg, "sys", Mock(platform="win32", executable=sys.executable)))
        self.enterContext(patch.object(bg.subprocess, "CREATE_NO_WINDOW", 0, create=True))
        self.launch = self.enterContext(patch.object(bg.subprocess, "Popen"))
        self.root = home / "1872"
        exe = self.root / "NXBIN" / "run_journal.exe"
        exe.parent.mkdir(parents=True)
        exe.touch()
        self.menu = StrictMenu("parametric")
        bg.register(self.menu, self.root)
        self.epoch = "a" * 32
        report = dict(status="selected", pending=False, epoch=self.epoch,
                      installation=dict(root=str(self.root), version="1872",
                                        runner_present=True, fingerprint="b"*64))
        sessions = Mock()
        sessions.pin.return_value = report["installation"]
        self.models = route.register(self.menu, [self.root], sessions, Lock(),
                                     lambda: (report, {}), lambda: False)
        self.models.select(report)
        self.assertTrue(report["model_ready"])

    def test_preview_and_journal_compile_without_mutation(self):
        shapes = journal.geometry()
        for width in (24, 36):
            data = request(width)
            preview = batch.normalize(data)
            self.assertEqual(preview["request"], request(width))
            self.assertAlmostEqual(preview["expected_mm3"], 400 * width - 40 * math.pi)
            plan, cuts, volume = shapes.recipe(data)
            self.assertEqual((plan["op"], cuts), ("compound", []))
            self.assertEqual(volume, preview["expected_mm3"])
            self.assertEqual(plan["steps"][0]["params"]["w"], width)
            self.assertEqual(data, request(width))
        self.launch.assert_not_called()

    def test_native_copy_request_in_both_routes(self):
        sample = batch.read_input(Path(__file__).resolve().parents[1] / "examples/native-parts703.json")[0]
        params = dict(source_task_id="1"*32, source_sha256="2"*64, kind=sample["shape"],
                      base=sample["params"], changes={"foot":14})
        item = dict(shape="native_edit", params=params)
        with patch.object(bg, "_edit_source", side_effect=ValueError("mismatch")):
            with self.assertRaises(ValueError):
                self.menu._tool_manager.get_tool("nxak_model_submit").fn(self.epoch, request_id="change", **item)
            self.assertEqual(self.models.ledger.recent(), [])
            self.launch.assert_not_called()
        with patch.object(bg, "_edit_source"):
            for name, extra in (("nx_background_submit", {}),
                                ("nxak_model_submit", dict(epoch=self.epoch, request_id="change"))):
                reply = asyncio.run(self.menu.call_tool(name, dict(item, **extra)))[1]
                self.assertEqual(bg.shapes.read_json(bg.folder(reply["task_id"]) / "request.json"), item)
        self.assertEqual(self.launch.call_count, 2)

    def test_native_recipes_keep_dimensions_in_both_routes(self):
        for kind in ("native-hub", "native-shaft"):
            sample, = batch.read_input(Path(__file__).resolve().parents[1] / "examples" / (kind + ".json"))
            for name, extra in (("nx_background_submit", {}),
                                ("nxak_model_submit", dict(epoch=self.epoch, request_id=kind))):
                reply = asyncio.run(self.menu.call_tool(name, dict(sample, **extra)))[1]
                self.assertEqual(bg.shapes.read_json(bg.folder(reply["task_id"]) / "request.json"), sample)
        self.assertEqual(self.launch.call_count, 4)

    def test_both_schemas_and_stored_requests(self):
        tools = {t.name: t for t in asyncio.run(self.menu.list_tools())}
        for name, extra in (("nx_background_submit", {}),
                            ("nxak_model_submit", dict(epoch=self.epoch, request_id="plate-1"))):
            self.assertIn("parametric", tools[name].inputSchema["properties"]["shape"]["enum"])
            reply = asyncio.run(self.menu.call_tool(name, dict(request(), **extra)))[1]
            path = bg.folder(reply["task_id"])
            self.assertEqual(bg.shapes.read_json(path / "request.json"), request())
            self.assertEqual(self.launch.call_args.args[0][7], bg.shapes.digest(request()))
        self.assertEqual(self.launch.call_count, 2)
        self.assertEqual(self.models.ledger.lookup(request_id="plate-1").task_id, reply["task_id"])

    def test_reject_before_ledger_and_launch(self):
        submit = self.menu._tool_manager.get_tool("nxak_model_submit").fn
        for width in (3, "$unknown", True):
            with self.assertRaises(ValueError):
                submit(self.epoch, request_id="plate-2", **request(width))
        self.assertEqual(self.models.ledger.recent(), [])
        self.launch.assert_not_called()

    def test_journal_failure_retains_operation(self):
        key = self.menu._tool_manager.get_tool("nx_background_submit").fn(**request())["task_id"]
        shapes, session, nx = journal.geometry(), Mock(), Mock()
        session.Parts.Work = None

        def create(*args):
            session.Parts.Work = Mock()
            return session.Parts.Work

        session.Parts.NewDisplay.side_effect = create
        failure = RuntimeError("failed")
        failure.step_index = 2
        with patch.dict(os.environ, {"NXAK_JOB_HOME": str(bg.job_home()),
                                    "NXAK_REQUEST_DIGEST": shapes.digest(request())}), \
             patch.object(journal, "geometry", return_value=shapes), \
             patch.object(shapes, "execute", side_effect=failure), \
             self.assertRaises(RuntimeError):
            journal.build(nx, session, key)
        bg.write(bg.folder(key), "failed", stage="runner")
        self.assertEqual(bg.status(key)["failed_operation"], 2)
        session.Parts.Work.Save.assert_not_called()
