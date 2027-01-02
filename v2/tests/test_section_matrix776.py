# SPDX-License-Identifier: LicenseRef-NXAK-Personal-1.1
"""Synthetic, offline cross-section observations."""
import json
import unittest
from copy import deepcopy

from section_matrix776 import summarize, validate_expectations


def pair(y, n=1):
    frame = dict(origin=[0., y, 0.], axis=[1., 0., 0.], up=[0., 0., 1.], offsets=list(range(n)))
    target = dict(spec=deepcopy(frame), image_sha256="1"*64, tolerance_mm=.02, rows=[
        dict(offset=i, intervals=[[-5, -3], [1, 6]], evidence_id="A-A."+str(i), estimated=False)
        for i in range(n)])
    report = dict(spec=frame, method="uf_trace_bidirectional", units="mm", tolerance_mm=.0001,
                  uncertain=False, max_error_mm=0., rows=[
                      dict(offset=i, intervals=[[-5, -3], [1, 6]], uncertain=False, error_mm=0., reason="")
                      for i in range(n)])
    receipt = dict(section=report, task_id="a"*32, artifact_sha256="2"*64,
                   artifact_integrity="matched", scope="sampled_material_intervals",
                   drawing_binding=dict(image_sha256="1"*64, plan_digest="3"*64),
                   comparison=dict(verified=True))
    return receipt, target


def fixture(n=1):
    a, b = pair(0, n)
    c, d = pair(5, n)
    return [a, c], [b, d]


class Matrix(unittest.TestCase):
    def test_recomputes_not_cached_flags(self):
        obs, targets = fixture()
        obs[1]["comparison"]["verified"] = False
        out = summarize(obs, targets)
        self.assertTrue(out["verified"])
        self.assertFalse(out["whole_drawing_verified"])
        self.assertFalse(out["submitted"])
        self.assertFalse(out["auto_submit_allowed"])
        obs[0]["section"]["rows"][0]["intervals"] = [[-5, -2], [1, 4]]
        out = summarize(obs, targets)
        self.assertEqual(out["status"], "mismatch")
        self.assertTrue(out["manual_review_required"])
        section = out["sections"][0]
        issue = section["issues"][0]
        self.assertEqual(issue["missing_largest_mm"], [4, 6])
        self.assertEqual(issue["extra_largest_mm"], [-3, -2])
        self.assertEqual(issue["worst_width_delta_mm"], -2)
        self.assertEqual(issue["worst_gap_delta_mm"], -1)
        self.assertEqual(section["hypotheses"], [])

    def test_frame_hypotheses_do_not_correct_or_submit(self):
        obs, targets = fixture()
        obs[0]["section"]["rows"][0]["intervals"] = [[-3, -1], [3, 8]]
        obs[1]["section"]["rows"][0]["intervals"] = [[-6, -1], [3, 5]]
        saved = deepcopy((obs, targets))
        out = summarize(obs, targets)
        self.assertEqual(out["counts"]["mismatch"], 2)
        self.assertFalse(out["submitted"])
        a, b = out["sections"]
        self.assertEqual(a["hypotheses"][0]["measured_minus_nominal_mm"], 2)
        self.assertEqual(b["hypotheses"][0]["kind"], "possible_axis_reflection")
        self.assertEqual(saved, (obs, targets))

    def test_uncertainty_survives_mismatch(self):
        obs, targets = fixture()
        targets[0]["rows"][0]["estimated"] = True
        self.assertEqual(summarize(obs, targets)["status"], "uncertain")
        r = obs[1]["section"]
        r["rows"][0]["intervals"] = []
        out = summarize(obs, targets)
        self.assertEqual(out["status"], "mismatch")
        self.assertTrue(out["uncertain"])
        self.assertEqual(out["sections"][1]["issues"][0]["reason"], "interval_count")
        targets[1]["rows"][0]["intervals"] = []
        targets[0]["rows"][0]["estimated"] = False
        out = summarize(obs, targets)
        self.assertEqual(out["status"], "uncertain")
        self.assertTrue(out["sections"][1]["review_sampling_location"])
        r.update(uncertain=True, max_error_mm=None)
        r["rows"][0].update(uncertain=True, reason="tangent_or_boundary", error_mm=None)
        out = summarize(obs, targets)
        self.assertFalse(out["verified"])
        self.assertIsNone(out["sections"][1]["issues"][0]["missing_mm"])

    def test_mixed_or_missing_identity(self):
        for key, value in (("task_id", "b"*32), ("artifact_sha256", "c"*64),
                           ("artifact_integrity", "unverified"), ("scope", "other"),
                           ("drawing_binding", None), ("image_sha256", "d"*64),
                           ("plan_digest", "e"*64), ("plan_digest", "0"*64)):
            obs, targets = fixture()
            row = obs[1]["drawing_binding"] if key in ("image_sha256", "plan_digest") else obs[1]
            row[key] = value
            with self.subTest(key=key), self.assertRaises(ValueError):
                summarize(obs, targets)

    def test_invalid_sampling_frame(self):
        obs, targets = fixture()
        with self.assertRaises(ValueError):
            summarize(obs[::-1], targets)
        with self.assertRaises(ValueError):
            summarize(obs[:1], targets)
        with self.assertRaises(ValueError):
            validate_expectations(targets[:1])
        targets[1]["image_sha256"] = "4"*64
        with self.assertRaises(ValueError):
            validate_expectations(targets)
        targets[1] = deepcopy(targets[0])
        targets[1]["spec"].update(axis=[-1, 0, 0], origin=[50., 0., 0.])
        with self.assertRaises(ValueError):
            validate_expectations(targets)

    def test_size_limits_and_truncation(self):
        obs, targets = fixture(33)
        with self.assertRaises(ValueError):
            summarize(obs, targets)
        pairs = [pair(i, 8) for i in range(8)]
        obs, targets = map(list, zip(*pairs))
        for receipt, target in pairs:
            for row in receipt["section"]["rows"]:
                row["intervals"][0][1] = -2.
            for row in target["rows"]:
                row["evidence_id"] = "图"*64
        out = summarize(obs, targets)
        self.assertLessEqual(len(json.dumps(out)), 49152)
        self.assertEqual(out["counts"]["mismatch"], 8)
        self.assertEqual(out["sections"][0]["omitted_issues"], 5)
        self.assertEqual(len(out["sections"][0]["issues"]), 3)
        with self.assertRaises(ValueError):
            validate_expectations(targets+targets[:1])
