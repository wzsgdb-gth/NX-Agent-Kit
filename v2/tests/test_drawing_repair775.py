# SPDX-License-Identifier: LicenseRef-NXAK-Personal-1.1
from copy import deepcopy
from pathlib import Path
import unittest

import drawing_repair775 as repair
import plan771


class DrawingRepair(unittest.TestCase):
    def setUp(self):
        path = Path(__file__).resolve().parents[1]/"examples"/"checked-mount771.json"
        self.doc = plan771.parse(path.read_text(encoding="utf8"))
        self.bore = self.doc["steps"][2]

    def test_center_proposal_is_detached_and_rechecked(self):
        self.bore["center"] = [1, 0]
        old = deepcopy(self.doc)
        with self.assertRaisesRegex(ValueError, "deviation"):
            plan771.compile_plan(self.doc)
        result = repair.suggest(self.doc)
        self.assertEqual(old, self.doc)
        candidate = result["candidate_document"]
        self.assertEqual(candidate["steps"][2]["center"], [0, 0])
        self.assertEqual(candidate["hole_groups"], old["hole_groups"])
        self.assertEqual(candidate["drawing"], old["drawing"])
        self.assertEqual(candidate["target"], old["target"])
        self.assertTrue(result["requires_review"])
        self.assertFalse(result["submitted"] or result["nx_executed"])
        self.assertEqual(result["candidate_digest"], plan771.compile_plan(candidate)[1]["digest"])
        self.assertIsNone(repair.suggest(candidate))

    def test_radius_and_center_use_one_step(self):
        self.bore.update(radius=11, center=[0, 1])
        self.doc["hole_groups"][0]["diameter"] = ["mul", 2, "$boreR"]
        result = repair.suggest(self.doc)
        self.assertEqual([x["field"] for x in result["changes"]], ["center", "radius"])
        self.assertEqual(plan771.compile_plan(result["candidate_document"])[0][2][-1], 12)

    def test_refuse_detached_dimension(self):
        self.doc["hole_groups"][0]["diameter"] = 22
        self.assertIsNone(repair.suggest(self.doc))

    def test_skip_valid_and_within_tolerance(self):
        self.assertIsNone(repair.suggest(self.doc))
        self.bore["center"] = [.005, 0]
        self.assertIsNone(repair.suggest(self.doc))

    def test_never_change_pattern_or_multiple_cuts(self):
        self.doc["steps"][3]["center"] = [35,0]
        self.assertIsNone(repair.suggest(self.doc))
        self.bore["center"] = [1,0]
        self.assertIsNone(repair.suggest(self.doc))

    def test_index_after_pattern(self):
        steps = self.doc["steps"]
        steps[2], steps[3] = steps[3], steps[2]
        bore, ring = self.doc["hole_groups"]
        bore["indices"] = [9]
        ring["indices"] = [3,4,5,6,7,8]
        self.bore["center"] = [1,0]
        change = repair.suggest(self.doc)["changes"][0]
        self.assertEqual((change["step"], change["expanded_step"]), (4,9))

    def test_reject_clarification_and_untrusted_group(self):
        self.bore["center"] = [1,0]
        for key in ("assumptions", "unresolved"):
            with self.subTest(key=key):
                doc = deepcopy(self.doc)
                doc["drawing"][key] = ["Verify bore center"]
                self.assertIsNone(repair.suggest(doc))
        for extra in ({"indices":[True]}, {"indices":[201]}, {"axis":"X"},
                      {"tolerance_mm":-1}, {"centers":[[500,0]]}, {"diameter":0}):
            with self.subTest(extra=extra):
                doc = deepcopy(self.doc)
                doc["hole_groups"][0].update(extra)
                self.assertIsNone(repair.suggest(doc))

    def test_refuse_conflicting_second_group(self):
        self.bore["center"] = [1,0]
        self.doc["hole_groups"].append(deepcopy(self.doc["hole_groups"][0]))
        self.assertIsNone(repair.suggest(self.doc))

    def test_review_invalidation(self):
        import json
        import drawing_mcp771
        session = drawing_mcp771.Session()
        old = session.review(json.dumps(self.doc))["digest"]
        self.bore["center"] = [1, 0]
        result = session.review(json.dumps(self.doc), suggest_repair=True)
        self.assertFalse(result["reviewed"] or result["submitted"] or result["nx_executed"])
        self.assertIsNone(session.pending)
        with self.assertRaises(ValueError):
            session.submit(old)
        repair = result["repair"]
        fresh = session.review(json.dumps(repair["candidate_document"]))
        self.assertEqual(fresh["digest"],repair["candidate_digest"])
        self.assertTrue(fresh["background"]["ready"])
