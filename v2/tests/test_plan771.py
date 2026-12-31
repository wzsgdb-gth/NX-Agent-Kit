import ast
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import drawing_mcp771 as bridge
import drawing_live771 as live
import plan771

HERE = Path(__file__).resolve().parents[1]


class DrawingPlan(unittest.TestCase):
    def setUp(self):
        self.raw = (HERE/"examples/drawing771.json").read_text("utf8")
        self.doc = plan771.parse(self.raw)

    def test_execution_modules_and_compiler(self):
        for name in live.SOURCES:
            ast.parse(live.source(name).read_bytes(), feature_version=(3, 7))
        steps, summary = live.load_engine().compile_plan(self.doc)
        self.assertEqual(len(steps), 9)
        self.assertEqual(summary["operations"], 9)
        self.assertTrue(summary["volume_checked"])
        self.assertEqual(summary["unused"], [])
        self.assertEqual(summary["digest"], plan771.compile_plan(self.doc)[1]["digest"])
        self.doc["drawing"]["dimensions"]["spacing"]["mm"] = 35
        moved, new = plan771.compile_plan(self.doc)
        self.assertNotEqual(summary["digest"], new["digest"])
        self.assertNotEqual(steps[-1], moved[-1])

    def test_refuse_bad_document(self):
        for raw in ('{"a":3,"a":2}', '{"x":NaN}', '[]', ' '*26001):
            with self.assertRaises(ValueError):
                plan771.parse(raw)
        with self.assertRaises(ValueError):
            plan771.compile_plan(dict(self.doc, path="user.prt"))
        with self.assertRaises(ValueError):
            plan771.compile_plan(dict(self.doc, target={"size_mm":[120,120,24]}))
        with self.assertRaises(ValueError):
            plan771.compile_plan(dict(self.doc, steps=[dict(self.doc["steps"][0], radius=48, end=24)]))

    def test_geometry_changes_without_part_name(self):
        self.doc["steps"] = [
            dict(stage="Web",mode="add",axis="Y",start=0,end="$foot",
                 shape="poly",points=[[0,0],[40,0],[0,20]])]
        self.doc["target"] = dict(size_mm=[40,10,20],volume_mm3=4000)
        ops, report = plan771.compile_plan(self.doc)
        self.assertEqual(len(ops), 1)
        self.assertEqual(ops[0][2:6], ("poly","Y",0,10))
        self.assertEqual(report["linked"],["foot"])

    def test_review_is_one_use_and_rejected_review_resets(self):
        s = bridge.Session()
        key = s.review(self.raw)["digest"]
        with self.assertRaises(ValueError):
            s.review("{}")
        with self.assertRaises(ValueError):
            s.submit(key)
        s.review(self.raw)
        with patch.object(bridge.channel,"state_path",return_value=Path(__file__)), \
                patch.object(bridge.channel,"pin",return_value="pin"), \
                patch.object(bridge.channel,"query",side_effect=EOFError) as send:
            self.assertEqual(s.submit(key), dict(state="uncertain",retry=False))
            with self.assertRaises(ValueError):
                s.submit(key)
            send.assert_called_once()

    def test_image_binding(self):
        with TemporaryDirectory() as tmp:
            p = Path(tmp)/"drawing.png"
            p.write_bytes(b"not a png")
            with self.assertRaises(ValueError):
                bridge.Session(p)
            p.write_bytes(b"\x89PNG\r\n\x1a\n"+"test".encode())
            s = bridge.Session(p)
            with self.assertRaises(ValueError):
                s.review(self.raw)
            self.doc["image_sha256"] = s.image[2]
            self.assertTrue(s.review(json.dumps(self.doc))["image_bound"])

    def test_no_cross_task_status(self):
        with TemporaryDirectory() as tmp:
            p = Path(tmp)/"status.json"
            s = bridge.Session()
            p.write_text(json.dumps(dict(binding=s.binding, task_id="one",state="completed")))
            with patch.object(bridge.live, "STATUS", p):
                self.assertEqual(s.status("two")["state"], "no_matching_receipt")
                self.assertEqual(s.status("one")["state"], "completed")
