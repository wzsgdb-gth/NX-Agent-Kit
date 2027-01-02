import ast
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace as NS
import unittest
from unittest.mock import Mock, patch

import drawing_live771 as bridge


class DrawingLive(unittest.TestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.legacy = Path(self.tmp.name).resolve() / "state.json"
        self.replace(bridge, "STATUS", self.legacy)
        self.task = "ca"*16
        self.status = bridge.receipt_path(self.task)
        self.replace(bridge.time, "sleep", Mock())
        self.summary = dict(unchecked_cuts=[2,3], title="Example", stages=["Base", "Drill"], operations=3,
                            digest="d"*64, assumptions=["Approximate"], size_mm=[40,20,5])
        self.engine = Mock()
        self.engine.parse.return_value = {}
        self.engine.compile_plan.return_value = ([], self.summary)
        self.replace(bridge, "load_engine", Mock(return_value=self.engine))
        self.replace(bridge, "identity", Mock(return_value="screened"))
        self.wait = self.replace(bridge, "wait_for_request",
                                 Mock(return_value=("{}", self.summary, self.task)))
        self.ask = Mock(return_value=1)
        self.session = Mock()
        self.nx = NS(Part=NS(Units=NS(Millimeters=1)), BasePart=NS(Units=NS(Millimeters=1)),
                     Session=NS(MarkVisibility=NS(Visible=1)),
                     View=NS(Canned=NS(Isometric=1), ScaleAdjustment=NS(Fit=1)))
        self.part = Mock(Tag=100, PartUnits=1, Bodies=[], Features=[])
        self.session.Parts.Work = self.session.Parts.Display = self.part
        self.session.Parts.NewDisplay.side_effect = self.new
        self.engine.execute.side_effect = self.create

    def replace(self, obj, key, value):
        p = patch.object(obj, key, value)
        self.addCleanup(p.stop)
        return p.start()

    def new(self, target, units):
        self.part.FullPath = target
        return self.part

    def create(self, nx, session, document, progress, guard, events):
        self.part.Bodies = [NS(IsSolidBody=True)]
        self.part.Features = [NS(Tag=1), NS(Tag=2)]
        for name in self.summary["stages"]:
            progress(name)
        return dict(digest=self.summary["digest"], operations=3,
                    bounds_mm=[0,0,0,40,20,5], volume_mm3=3800.)

    def run_plan(self):
        return bridge.execute(self.nx, self.session, self.ask)

    def test_syntax(self):
        ast.parse(Path(bridge.__file__).read_bytes(), feature_version=(3, 7))

    def test_denied(self):
        self.ask.return_value = 2
        self.assertEqual(self.run_plan()["state"], "cancelled")
        self.session.Parts.NewDisplay.assert_not_called()
        self.engine.execute.assert_not_called()

    def test_no_request(self):
        self.wait.return_value = None
        self.assertEqual(self.run_plan()["state"], "expired")
        self.ask.assert_not_called()
        self.session.Parts.NewDisplay.assert_not_called()

        self.assertFalse(self.status.exists())
        self.assertFalse(self.legacy.exists())

    def test_busy_endpoint_leaves_previous_state_alone(self):
        self.legacy.write_bytes(b"old")
        self.wait.side_effect = FileExistsError
        self.assertEqual(self.run_plan()["state"], "endpoint_busy")
        self.assertEqual(self.legacy.read_bytes(), b"old")
        self.assertFalse(self.status.exists())
        self.ask.assert_not_called()

    def test_separate_receipts_and_no_replacement(self):
        self.ask.return_value = 2
        self.run_plan()
        first = self.status.read_bytes()
        with self.assertRaises(FileExistsError):
            self.run_plan()
        other = "cd"*16
        self.wait.return_value = ("{}", self.summary, other)
        self.run_plan()
        self.assertEqual(self.status.read_bytes(), first)
        self.assertEqual(json.loads(bridge.receipt_path(other).read_bytes())["task_id"], other)
        self.assertFalse(self.legacy.exists())
        self.assertEqual(self.ask.call_count, 2)
        self.assertIn("NX PID %d" % os.getpid(), self.ask.call_args[0][1])
        for invalid in ("../escape", "ZZ"*16, "ab"*15, None):
            with self.assertRaises(ValueError):
                bridge.receipt_path(invalid)

    def test_stale_approval(self):
        self.replace(bridge.time, "monotonic", Mock(side_effect=[0, 301]))
        self.assertEqual(self.run_plan()["state"], "expired")
        self.session.Parts.NewDisplay.assert_not_called()

    def test_identity_changed(self):
        bridge.identity.side_effect = ["v1", "v1", "v2"]
        self.assertEqual(self.run_plan()["state"], "plan_changed")
        self.session.Parts.NewDisplay.assert_not_called()

    def test_changed_document(self):
        self.engine.compile_plan.return_value = ([], dict(self.summary, digest="0"*64))
        self.assertEqual(self.run_plan()["state"], "plan_changed")
        self.session.Parts.NewDisplay.assert_not_called()

    def test_displayed_stages(self):
        result = self.run_plan()
        self.assertEqual(result["state"], "completed")
        self.assertEqual(result["digest"], self.summary["digest"])
        self.assertEqual(result["stages"], 2)
        self.assertEqual(result["completed_operations"], 3)
        self.assertIn("Unmeasured cylindrical cuts (steps): 2, 3", self.ask.call_args[0][1])
        self.assertEqual(result["unchecked_cuts"], [2, 3])
        self.assertEqual(result["hole_readings"], [])
        self.assertFalse(result["retry_allowed"])
        self.assertFalse(result["saved"])
        self.assertEqual(result["solid_count"], 1)
        self.assertEqual(result["feature_count"], 2)
        self.assertEqual(result["volume_mm3"], 3800.)
        self.assertEqual(self.part.ModelingViews.WorkView.UpdateDisplay.call_count, 3)
        self.session.Parts.NewDisplay.assert_called_once()
        self.part.Save.assert_not_called()
        self.session.UndoToMark.assert_not_called()
        self.assertEqual(json.loads(self.status.read_bytes())["task_id"], result["task_id"])

    def test_no_second_undo_after_uncertain_step(self):
        def failed(nx, session, document, progress, guard, events):
            guard()
            events.append(dict(index=2, outcome="rollback_uncertain"))
            raise RuntimeError("step 2 (Drill): undo not verified")
        self.engine.execute.side_effect = failed
        with self.assertRaises(RuntimeError):
            self.run_plan()
        receipt = json.loads(self.status.read_bytes())
        self.assertEqual(receipt["state"], "rollback_uncertain")
        self.assertEqual(receipt["repairs"][0]["index"], 2)
        self.session.UndoToMark.assert_not_called()

    def test_bad_measurement(self):
        self.engine.execute.side_effect = RuntimeError("step 2 (Drill): cut failed")
        with self.assertRaises(RuntimeError):
            self.run_plan()
        receipt = json.loads(self.status.read_bytes())
        self.assertEqual(receipt["state"], "rolled_back")
        self.assertEqual(receipt["step_index"], 2)
        self.session.UndoToMark.assert_called_once()

    def test_no_undo_in_another_part(self):
        def changed(*args):
            self.session.Parts.Work = NS(Tag=202)
            raise RuntimeError()
        self.engine.execute.side_effect = changed
        with self.assertRaises(RuntimeError):
            self.run_plan()
        self.assertEqual(json.loads(self.status.read_bytes())["state"], "rollback_uncertain")
        self.session.UndoToMark.assert_not_called()


class DrawingListener(unittest.TestCase):
    def test_only_one_valid_request(self):
        channel = Mock()
        engine = Mock()
        engine.parse.side_effect = json.loads
        engine.canonical.return_value = "{}"
        engine.compile_plan.return_value = ([], {"digest": "a"*64})
        ticket = "ab"*16

        def host(path, send, **kw):
            self.assertEqual(send("other")["state"], "rejected")
            self.assertEqual(send(bridge.REQUEST + "{}")["state"], "rejected")
            hello = send("identify:" + "a"*64)
            self.assertEqual(hello["pid"], os.getpid())
            self.assertTrue(0 < hello["remaining_ms"] <= 180000)
            self.assertEqual(hello["task_id"], ticket)
            another = send("identify:" + "a"*64)
            self.assertNotEqual(another["task_id"], ticket)
            wrong = send("identify:" + "c"*64)
            self.assertEqual(send(bridge.REQUEST+wrong["task_id"]+":{}")["reason"], "wrong_plan")
            prefix = bridge.REQUEST + ticket + ":"
            self.assertEqual(send(prefix + "X"*26001)["reason"], "invalid_size_or_encoding")
            self.assertEqual(send(prefix + "{")["reason"], "invalid_plan")
            self.assertEqual(send(prefix + "{ }")["reason"], "noncanonical_plan")
            ack = send(prefix + "{}")
            self.assertEqual(ack["task_id"], ticket)
            self.assertEqual(ack["state"], "awaiting_nx_confirmation")
            self.assertTrue(kw["stop"].is_set())
            self.assertEqual(send(bridge.REQUEST+another["task_id"]+":{}")["state"], "rejected")
        channel.host.side_effect = host
        with TemporaryDirectory() as tmp, patch.object(bridge, "sibling", return_value=channel), \
                patch.object(bridge, "identity", return_value="v"), \
                patch.object(bridge, "STATUS", Path(tmp).resolve() / "status.json"):
            channel.state_path.return_value = Path(tmp).resolve() / "endpoint.json"
            result = bridge.wait_for_request(engine, "v", ticket)
        self.assertEqual(result, ("{}", {"digest":"a"*64}, ticket))
        self.assertEqual(engine.compile_plan.call_count, 2)
