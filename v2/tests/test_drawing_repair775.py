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

    def test_single_repair_must_pass_background_geometry(self):
        import json
        import drawing_mcp771
        self.bore["center"] = [1, 0]
        self.doc["target"]["volume_mm3"] = 2000
        old = deepcopy(self.doc)
        self.assertIsNone(repair.suggest(self.doc))
        self.assertEqual(self.doc, old)
        session = drawing_mcp771.Session()
        with self.assertRaisesRegex(ValueError, "deviation"):
            session.review(json.dumps(self.doc), suggest_repair=True)
        self.assertIsNone(session.pending)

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

class BatchRepair(unittest.TestCase):
    def setUp(self):
        self.doc = dict(
            drawing=dict(title="Drilled plate", units="mm", views=["Front"],
                         dimensions=dict(t=dict(view="Front", source="marked", mm=8)),
                         assumptions=[], unresolved=[]),
            target=dict(size_mm=[100,60,8]),
            steps=[dict(stage="Base", mode="add", shape="box", axis="Z", rect=[0,0,100,60],
                        start=0, end="$t")],
            hole_groups=[dict(name="Mount", axis="Z", diameter=6, tolerance_mm=.01,
                              indices=[2,3,4], centers=[[15,25],[45,25],[75,25]])])
        self.hole = dict(stage="Hole", mode="cut", shape="cyl", axis="Z", start=-1,
                         end=9, center=[14,25], radius=3)
        self.pattern = dict(self.hole, repeat=dict(count=3, delta=[32,0,0]))
        self.doc["steps"].append(self.pattern)

    def mirrored(self):
        self.pattern.pop("repeat")
        self.pattern.update(center=[19,25], mirror=dict(axis="X", at=50))
        self.doc["hole_groups"][0].update(indices=[2,3], centers=[[20,25],[80,25]])

    def test_mirror_pair_batch_review(self):
        import json
        import drawing_mcp771
        self.mirrored()
        self.pattern["radius"] = 2
        old = deepcopy(self.doc)
        session = drawing_mcp771.Session()
        self.assertIsNone(repair.suggest(self.doc))
        report = session.review(json.dumps(self.doc), batch_repair=True)
        self.assertFalse(report["reviewed"] or report["submitted"] or report["nx_executed"])
        self.assertIsNone(session.pending)
        proposal = report["repair"]
        self.assertTrue(proposal["requires_review"])
        self.assertEqual(self.doc, old)
        self.assertEqual([(c["field"], c["expanded_step"], c["count"]) for c in proposal["changes"]],
                         [("center",2,2), ("radius",2,2)])
        candidate = proposal["candidate_document"]
        self.assertEqual(candidate["hole_groups"], old["hole_groups"])
        self.assertEqual(candidate["steps"][1]["mirror"], self.pattern["mirror"])
        self.assertEqual([step[6:] for step in plan771.compile_plan(candidate)[0][1:]],
                         [(20,25,3), (80,25,3)])
        fresh = session.review(json.dumps(candidate))
        self.assertTrue(fresh["reviewed"] and fresh["background"]["ready"])
        self.assertEqual(fresh["digest"], proposal["candidate_digest"])
        self.assertIsNone(repair.suggest_batch(candidate))

    def test_mirror_reverse_order_and_linked_plane(self):
        self.mirrored()
        self.pattern.update(center=[20,14], mirror=dict(axis="Y",at=["add","$t",22]))
        self.doc["hole_groups"][0].update(indices=[3,2], centers=[[20,45],[20,15]])
        result = repair.suggest_batch(self.doc)
        step = result["candidate_document"]["steps"][1]
        self.assertEqual(step["center"], [20,15])
        self.assertEqual(step["mirror"], self.pattern["mirror"])

    def test_mirror_reject_unconfirmed_or_conflicting_pair(self):
        self.mirrored()
        for ids, centers in [([2],[[20,25]]),([3],[[80,25]]),
                             ([2,3],[[20,25],[80.001,25]]),([2,3],[[20,25],[80,25.001]]),
                             ([2,3],[[50,25],[50,25]])]:
            doc = deepcopy(self.doc)
            doc["hole_groups"][0].update(indices=ids, centers=centers)
            self.assertIsNone(repair.suggest_batch(doc))
        for fields in (dict(center=["$t",25]), dict(radius=["div","$t",4]),
                       dict(mirror=dict(axis="Z",at=4)), dict(mirror=dict(axis="X",at=49))):
            doc = deepcopy(self.doc)
            doc["steps"][1].update(fields)
            self.assertIsNone(repair.suggest_batch(doc))
        self.doc["target"]["volume_mm3"] = 2000
        self.assertIsNone(repair.suggest_batch(self.doc))

    def test_linear(self):
        old = deepcopy(self.doc)
        self.assertIsNone(repair.suggest(self.doc))
        proposal = repair.suggest_batch(self.doc)
        self.assertEqual(self.doc, old)
        self.assertEqual([row["field"] for row in proposal["changes"]], ["center","repeat.delta"])
        candidate = proposal["candidate_document"]
        self.assertEqual(candidate["hole_groups"], self.doc["hole_groups"])
        self.assertEqual(candidate["steps"][1]["repeat"]["count"], 3)
        steps, summary = plan771.compile_plan(candidate)
        self.assertEqual([tuple(op[6:8]) for op in steps[1:]], [(15,25),(45,25),(75,25)])
        self.assertEqual(proposal["candidate_digest"], summary["digest"])
        self.assertFalse(proposal["submitted"] or proposal["nx_executed"])
        self.assertTrue(proposal["requires_review"])
        self.assertIsNone(repair.suggest_batch(candidate))

    def test_linear_radius_and_pitch(self):
        self.pattern["radius"] = 2
        result = repair.suggest_batch(self.doc)
        self.assertEqual(result["changes"][-1]["field"], "radius")
        steps, _ = plan771.compile_plan(result["candidate_document"])
        self.assertEqual([s[-1] for s in steps[1:]], [3,3,3])

    def test_partial_or_non_linear(self):
        g = self.doc["hole_groups"][0]
        g["centers"][-1][0] = 75.001
        self.assertIsNone(repair.suggest_batch(self.doc))
        g["centers"].pop()
        g["indices"].pop()
        self.assertIsNone(repair.suggest_batch(self.doc))

    def test_nonplanar_and_linked_delta(self):
        for delta in ([32,0,.1], [["mul",4,"$t"],0,0]):
            self.pattern["repeat"]["delta"] = delta
            self.assertIsNone(repair.suggest_batch(self.doc))

    def test_multi_standalone_and_atomic_failure(self):
        self.doc["steps"][1:] = [dict(self.hole, center=[x,25]) for x in (14,45,74)]
        self.assertIsNone(repair.suggest(self.doc))
        proposal = repair.suggest_batch(self.doc)
        self.assertEqual([c["step"] for c in proposal["changes"]], [2,4])
        self.doc["steps"][3]["center"][0] = ["add",66,"$t"]
        self.assertIsNone(repair.suggest_batch(self.doc))

    def test_bad_volume(self):
        self.doc["target"]["volume_mm3"] = 2000
        self.assertIsNone(repair.suggest_batch(self.doc))

    def test_mixed_axes_and_pattern(self):
        path = Path(__file__).resolve().parents[1]/"examples"/"checked-fork771.json"
        doc = plan771.parse(path.read_text(encoding="utf8"))
        doc["steps"][2]["center"][0] = 1
        doc["steps"][3]["repeat"]["delta"][0] = 89
        result = repair.suggest_batch(doc)
        self.assertEqual([c["step"] for c in result["changes"]], [3,4])
        self.assertEqual(result["candidate_document"]["steps"][2]["center"], [0,"$pinZ"])

    def test_limit_and_overlap(self):
        group = self.doc["hole_groups"][0]
        group["indices"] = list(range(2,11))
        group["centers"] = [[10*i,25] for i in range(1,10)]
        self.doc["steps"][1:] = [dict(self.hole,center=[x+1,y]) for x,y in group["centers"]]
        self.assertIsNone(repair.suggest_batch(self.doc))
        group["indices"].pop()
        group["centers"].pop()
        self.doc["steps"].pop()
        self.assertIsNotNone(repair.suggest_batch(self.doc))
        group["centers"][-1][0] = 72
        self.assertIsNone(repair.suggest_batch(self.doc))
