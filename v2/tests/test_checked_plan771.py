"""Exercise the common review and readback boundary with the same plans used in NX."""
import json
from pathlib import Path
import unittest
from unittest.mock import patch

import drawing_live771 as live
import drawing_mcp771 as mcp
import plan771


class CheckedDrawing(unittest.TestCase):
    def setUp(self):
        self.folder = Path(__file__).resolve().parents[1]/"examples"
        self.doc = self.load("mount")

    def load(self, name):
        return plan771.parse((self.folder/("checked-"+name+"771.json")).read_text("utf8"))

    def test_shared_contract(self):
        engine = live.load_engine()
        for name, n in (("fork", 5), ("mount", 7)):
            doc = self.load(name)
            summary = engine.compile_plan(doc)[1]
            review = mcp.Session().review(json.dumps(doc))
            self.assertEqual(summary["digest"], review["digest"])
            self.assertEqual((review["chain_count"], review["hole_count"]), (2,n))
            self.assertIn("Hole locations %d" % n, live.dialog(summary, "a"*32))
            self.assertEqual(review["unused"], [])
            self.assertFalse(review["nx_executed"])

    def test_diagnostics_clear_previous_review(self):
        s = mcp.Session()
        digest = s.review(json.dumps(self.doc))["digest"]
        self.doc["drawing"]["dimensions"]["rise"]["mm"] = 13
        with self.assertRaises(ValueError):
            s.review(json.dumps(self.doc))
        with self.assertRaises(ValueError):
            s.submit(digest)

    def test_shifted_bolt_pattern_same_volume(self):
        self.doc["steps"][-1]["center"] = [35,0]
        with self.assertRaises(ValueError):
            plan771.compile_plan(self.doc)

    def test_measurement_rechecks_drawing_tolerance(self):
        self.doc["hole_groups"] = self.doc["hole_groups"][:1]
        self.doc["hole_groups"][0]["tolerance_mm"] = .0001
        steps, _ = plan771.compile_plan(self.doc)
        with patch.object(plan771, "_bore_faces", return_value=[("Z",0,24,.0005,0,12)]):
            with self.assertRaises(ValueError):
                plan771.read_holes(None,None,self.doc,steps)

    def test_wrong_depth_axis_or_missing_face(self):
        self.doc["hole_groups"] = self.doc["hole_groups"][:1]
        steps, _ = plan771.compile_plan(self.doc)
        for wrong in ([], [("Z",26,27,0,0,12)], [("X",0,24,0,0,12)], [("Z",0,24,0,0,6)]):
            with patch.object(plan771, "_bore_faces", return_value=wrong):
                with self.assertRaisesRegex(ValueError, r"step 3") as failure:
                    plan771.read_holes(None,None,self.doc,steps)
                self.assertEqual(live.step_index(failure.exception, 9),3)

    def test_refilled_bore_checked_at_end(self):
        self.doc["hole_groups"] = self.doc["hole_groups"][:1]
        steps, _ = plan771.compile_plan(self.doc)
        with patch.object(plan771, "_bore_faces", return_value=[("Z",0,6,0,0,12),("Z",9,24,0,0,12)]):
            result = plan771.read_holes(None,None,self.doc,steps)
            self.assertEqual(result[0]["surfaces"],2)
            self.assertEqual(result[0]["diameter"],24)
