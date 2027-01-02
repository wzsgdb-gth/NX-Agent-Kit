# SPDX-License-Identifier: LicenseRef-NXAK-Personal-1.1
"""Reopened PRT evidence fixtures, independent of the plan compiler's output."""
import copy
import math
from pathlib import Path
import unittest

from drawing_verify775 import verify, verify_wall_spans
import plan771


def wall(axis, center, d, lo, hi):
    return dict(axis=axis, center=center, diameter=d, start=lo, end=hi)


class VerifyDrawing(unittest.TestCase):
    def load(self, name):
        path = Path(__file__).resolve().parents[1]/"examples"/("checked-"+name+"771.json")
        self.doc = plan771.parse(path.read_text("utf8"))
        self.steps, _ = plan771.compile_plan(self.doc)

    def setUp(self):
        self.load("mount")
        self.data = dict(body_count=1, bounds_mm=[-48,-48,0,48,48,24],
                         volume_mm3=83842.8247390044,
                         holes=[wall("Z", [36*math.cos(i*math.pi/3),36*math.sin(i*math.pi/3)],
                                     8,0,10) for i in range(6)] + [wall("Z",[0,0],24,0,24)])

    def result(self):
        return verify(self.doc, self.steps, self.data)

    def test_wall_only_comparison_has_no_body_or_volume_dependency(self):
        from unittest.mock import patch
        self.doc["target"].pop("volume_mm3")
        rows = list(reversed(self.data["holes"]))
        rows[0]["center"] = tuple(rows[0]["center"])
        before = copy.deepcopy(rows)
        with patch("builtins.__import__", side_effect=AssertionError("unexpected import")):
            result = verify_wall_spans(self.doc, self.steps, rows)
        self.assertEqual(set(result), {"verified", "issues", "expected_walls", "matches"})
        self.assertTrue(result["verified"], result)
        self.assertEqual(result["expected_walls"], 7)
        self.assertEqual(len(result["matches"]), 7)
        self.assertEqual(before, rows)

    def test_wall_only_rejects_partial_extra_unchecked_and_invalid_evidence(self):
        rows = self.data["holes"]
        for sample, issue in (([dict(rows[0], end=.01)] + rows[1:], "wall_mismatch"),
                              (rows + [wall("Z", [22, 0], 1, 0, 1)], "unexpected_walls"),
                              (rows[1:], "wall_mismatch"),
                              ([], "missing_wall_or_wrong_axis"),
                              ([dict(rows[0], start=True)], "invalid_hole_evidence"),
                              (rows*74, "invalid_hole_evidence")):
            with self.subTest(issue=issue):
                result = verify_wall_spans(self.doc, self.steps, sample)
                self.assertFalse(result["verified"])
                self.assertIn(issue, [item["code"] for item in result["issues"]])
                full = verify(self.doc, self.steps, dict(self.data, holes=sample))
                self.assertEqual({k:full[k] for k in result}, result)
        self.doc.pop("hole_groups")
        result = verify_wall_spans(self.doc, self.steps, [])
        self.assertFalse(result["verified"])
        self.assertEqual(result["issues"], [dict(code="missing_hole_dimensions", indices=list(range(3,10)))])

    def test_mount_shuffled(self):
        snapshot = copy.deepcopy((self.data, self.doc, self.steps))
        report = self.result()
        self.assertTrue(report["verified"], report)
        self.assertEqual(7, len(report["matches"]))
        self.assertEqual(snapshot, (self.data, self.doc, self.steps))
        self.doc["target"].pop("volume_mm3")
        self.assertTrue(self.result()["ok"])

    def test_missing_data_and_nan(self):
        for key in self.data:
            partial = dict(self.data)
            partial.pop(key)
            self.assertFalse(verify(self.doc, self.steps, partial)["ok"])
        for field in ("diameter", "start", "end"):
            for value in (float("nan"), float("inf"), True, "10", None, 10**400):
                data = copy.deepcopy(self.data)
                data["holes"][0][field] = value
                self.assertFalse(verify(self.doc, self.steps, data)["ok"])

    def test_equal_volume_different_geometry(self):
        for field, value in (("center",[36,.012]), ("axis","X"), ("diameter",8.03),
                             ("start",-1), ("end",11), ("end",8)):
            data = copy.deepcopy(self.data)
            data["holes"][0][field] = value
            result = verify(self.doc, self.steps, data)
            self.assertFalse(result["ok"], field)
            self.assertTrue(result["issues"])

    def test_one_to_one(self):
        self.data["holes"].append(self.data["holes"][0])
        self.assertFalse(self.result()["ok"])
        self.data["holes"].pop(1)
        self.assertFalse(self.result()["ok"])
        self.data["holes"].pop()
        self.assertFalse(self.result()["ok"])

    def test_nominal_extent_and_datum(self):
        self.data["bounds_mm"][0] += 1
        self.data["bounds_mm"][3] += 1
        self.assertIn("origin_mismatch", [i["code"] for i in self.result()["issues"]])
        self.data["bounds_mm"][0] -= 1
        self.assertIn("span_mismatch", [i["code"] for i in self.result()["issues"]])

    def test_body_count_and_volume(self):
        for key, value in (("body_count",True), ("body_count",2), ("volume_mm3",1),
                           ("bounds_mm",[0]*6), ("holes",[])):
            self.assertFalse(verify(self.doc, self.steps, {**self.data,key:value})["ok"])

    def test_unverified_group(self):
        self.doc["hole_groups"].pop()
        self.assertIn("missing_hole_dimensions", [i["code"] for i in self.result()["issues"]])

    def test_two_ears_same_drill(self):
        self.load("fork")
        self.data = dict(body_count=1, bounds_mm=[-55,-35,0,55,35,63],
                         volume_mm3=107289.38009881547,
                         holes=[wall("X",[0,45],14,22,32), wall("X",[0,45],14,-32,-22)] +
                         [wall("Z",[x,y],8,0,10) for x in (-45,45) for y in (-25,25)])
        result = self.result()
        self.assertTrue(result["ok"], result)
        self.assertEqual(6,result["expected_walls"])
        walls = verify_wall_spans(self.doc, self.steps, self.data["holes"])
        self.assertTrue(walls["verified"])
        self.assertEqual(walls["expected_walls"], 6)
        self.data["holes"].pop(0)
        self.assertFalse(verify_wall_spans(self.doc, self.steps, self.data["holes"])["verified"])
        self.assertFalse(self.result()["ok"])
        self.data["holes"][0]["end"] = 32
        self.assertFalse(self.result()["ok"])

    def test_web_drift_despite_individual_tolerance(self):
        self.doc["hole_groups"][1]["min_web_mm"] = 27.999
        self.steps, _ = plan771.compile_plan(self.doc)
        self.assertTrue(self.result()["ok"])
        self.data["holes"][0]["center"] = [35.992,0]
        self.assertIn("web_too_thin", [i["code"] for i in self.result()["issues"]])
        walls = verify_wall_spans(self.doc, self.steps, self.data["holes"])
        self.assertFalse(walls["verified"])
        self.assertIn("web_too_thin", [i["code"] for i in walls["issues"]])

    def test_attachment_is_bound_per_review(self):
        import base64
        import hashlib
        import json
        import background
        import drawing_mcp771
        agent = drawing_mcp771.Session()
        image = bytes.fromhex("89504e470d0a1a0a")
        encoded = base64.b64encode(image).decode()
        doc = dict(self.doc)
        doc.pop("image_sha256", None)
        raw = json.dumps(doc)
        review = agent.review(raw, image_base64=encoded)
        self.assertTrue(review["image_bound"] and review["background_only"])
        self.assertIsNone(agent.pending)
        self.assertIsNone(agent.image)
        self.assertNotIn(encoded, json.dumps(review))
        plan = review["drawing_json"]
        digest = review["digest"]
        args = review["background"]["submit_arguments"]
        integral = json.loads(json.dumps(args), parse_float=lambda x: int(float(x)) if float(x).is_integer() else float(x))
        binding, restored = background.bind_drawing(integral, plan, digest)
        self.assertEqual(background.shapes.digest(restored), background.shapes.digest(args))
        self.assertFalse(background._same_json({"x": [True]}, {"x": [1.0]}))
        self.assertFalse(background._same_json([2.00000001], [2]))
        self.assertEqual(binding,
                         dict(image_sha256=hashlib.sha256(image).hexdigest(), plan_digest=digest))
        for req, text, token in [(args, raw, digest), (args, plan, "a"*64),
                                  (dict(args, params={}), plan, digest)]:
            with self.assertRaises(ValueError):
                background.bind_drawing(req, text, token)
        unbound = agent.review(raw)
        self.assertFalse(unbound["image_bound"] or unbound["background_only"])
        self.assertIsNotNone(agent.pending)
        for session in (agent, drawing_mcp771.Session()):
            repeated = session.review(plan)
            self.assertEqual(repeated["digest"], digest)
            self.assertFalse(repeated["image_bound"])
            self.assertTrue(repeated["background_only"])
            self.assertIsNone(session.pending)
            with self.assertRaisesRegex(ValueError, "review required"):
                session.submit(digest)
        for other in ["not data!", base64.b64encode(image+b"x").decode()]:
            with self.assertRaises(ValueError):
                agent.review(plan, image_base64=other)
            self.assertIsNone(agent.pending)
        agent.image = drawing_mcp771.image_bytes(image)
        selected = agent.review(plan)
        self.assertTrue(selected["image_bound"])
        self.assertFalse(selected["background_only"])
        self.assertEqual(agent.pending[0], digest)
        with self.assertRaises(ValueError):
            agent.review(plan, image_base64=encoded)

    def test_verified_task_only(self):
        import json
        import background
        import drawing_mcp771
        from p9 import inspect_job
        from unittest.mock import patch
        raw = json.dumps(self.doc)
        agent = drawing_mcp771.Session()
        review = agent.review(raw)
        digest = review["digest"]
        result = dict(artifact_integrity="matched", artifact_sha256="f"*64,
                      state="completed", shape="compound",
                      dimensions_mm=review["background"]["submit_arguments"]["params"])
        def query(plan=digest):
            return inspect_job.inspect_drawing(Path("."), "a"*32, raw, plan)
        with patch.object(background, "status", return_value=result) as status, \
                patch.object(background, "folder", return_value=Path(".")), \
                patch.object(inspect_job, "_read_snapshot", return_value=self.data) as read:
            with self.assertRaisesRegex(ValueError, "digest mismatch"):
                query("0"*64)
            status.return_value = dict(result, dimensions_mm={"wrong": 1})
            with self.assertRaisesRegex(ValueError, "parameters differ"):
                query()
            status.return_value = dict(result, artifact_integrity="legacy_unverified")
            with self.assertRaisesRegex(ValueError, "expected completed"):
                query()
            read.assert_not_called()
            status.return_value = result
            status.return_value = dict(result, drawing_binding=dict(plan_digest="0"*64, image_sha256="1"*64))
            with self.assertRaisesRegex(ValueError, "differs from submission"):
                query()
            read.assert_not_called()
            status.return_value = result
            report = query()
            self.assertFalse(report["submission_bound"])
            self.assertEqual(report["source_scope"], "recipe_only")
            self.assertTrue(report["drawing_check"]["verified"])
            self.assertFalse(report["drawing_verified"] or report["submitted"])
            self.data["holes"].pop()
            self.assertFalse(query()["drawing_check"]["verified"])
            status.side_effect = [result, dict(result, artifact_sha256="b"*64)]
            with self.assertRaisesRegex(ValueError, "changed during"):
                query()

    def test_rotated_ear(self):
        from drawing_verify775 import _bounds, _overlap
        op = ("ear","add","poly","Y",-5,5,[(0,-6),(20,-6),(20,6,26,0),(0,6)])
        from unittest.mock import patch
        with patch("builtins.__import__", side_effect=AssertionError("unexpected import")):
            box = _bounds(op)
            self.assertEqual(box, [(0,26),(-5,5),(-6,6)])
            self.assertTrue(_overlap(op,1,20,0,4,box))
        with self.assertRaises(ValueError):
            _overlap(op,1,23,2,3,box)
