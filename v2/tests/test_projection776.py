# SPDX-License-Identifier: LicenseRef-NXAK-Personal-1.1
"""Synthetic orthographic samples. No NX process or file access."""
from copy import deepcopy
import json
import unittest

from projection776 import compare, validate


def fixture():
    image = "ab"*32
    frame = dict(origin=[1, 2, 3], axis=[0, 0, -1], up=[1, 0, 0], offsets=[-2, 0, 2])
    target = dict(frame=frame, image_sha256=image, occupied=[False, True, True])
    rows = [dict(offset=t, intervals=ranges, uncertain=False, reason="", error_mm=0.)
            for t, ranges in zip(frame["offsets"], [[], [[-3, -2], [1, 3]], [[-5, -1]]])]
    section = dict(spec=deepcopy(frame), method="uf_trace_bidirectional", units="mm",
                   tolerance_mm=.0001, uncertain=False, max_error_mm=0., rows=rows)
    receipt = dict(task_id="d"*32, scope="sampled_material_intervals",
                   artifact_sha256="e"*64, artifact_integrity="matched", section=section,
                   drawing_binding=dict(image_sha256=image, plan_digest="a"*64))
    return target, receipt


class Projection(unittest.TestCase):
    def test_signed_orthographic_views(self):
        for i in range(3):
            for sign in (1, -1):
                spec, receipt = fixture()
                spec["frame"].update(axis=[sign if j == i else 0 for j in range(3)],
                                     up=[int(j == (i+1) % 3) for j in range(3)])
                receipt["section"]["spec"] = deepcopy(spec["frame"])
                before = deepcopy((spec, receipt))
                result = compare(spec, receipt)
                self.assertEqual(before, (spec, receipt))
                self.assertTrue(result["verified"])
                self.assertEqual(result["counts"], dict(verified=3, uncertain=0, mismatch=0))
                self.assertEqual(result["scope"], "sampled_projection_occupancy")
                self.assertFalse(result["whole_drawing_verified"])
                self.assertFalse(result["submitted"])
                self.assertEqual([r["measured"] for r in result["rows"]], spec["occupied"])
                for key in ("task_id", "artifact_sha256"):
                    self.assertEqual(result[key], receipt[key])
                json.dumps(result, allow_nan=False)

    def test_uncertainty_and_mismatch_ignore_cached_comparison(self):
        spec, receipt = fixture()
        receipt["comparison"] = dict(verified=True)
        report = receipt["section"]
        report["uncertain"] = True
        report["rows"][0].update(uncertain=True, reason="tangent_or_boundary", error_mm=None)
        result = compare(spec, receipt)
        self.assertEqual(result["status"], "uncertain")
        self.assertIsNone(result["rows"][0]["measured"])
        self.assertEqual(result["rows"][0]["reason"], "tangent_or_boundary")
        report["rows"][1]["intervals"] = []
        result = compare(spec, receipt)
        self.assertFalse(result["verified"])
        self.assertTrue(result["uncertain"])
        self.assertEqual(result["status"], "mismatch")
        self.assertEqual(result["counts"], dict(verified=1, mismatch=1, uncertain=1))

    def test_bad_targets(self):
        spec, _ = fixture()
        for wrong in ([0, True, False], [True]*3, [False]*3, [True, False], "101", None):
            self.assertRaises(ValueError, validate, dict(spec, occupied=wrong))
        for wrong in ("F"*64, "0"*64, "abc", None):
            self.assertRaises(ValueError, validate, dict(spec, image_sha256=wrong))
        self.assertRaises(ValueError, validate, dict(spec, extra=True))
        for change in (dict(axis=[0, 1, 1]), dict(axis=[0, 1e-15, 1]),
                       dict(up=[0, 0, 1]), dict(offsets=[0, 1, 1])):
            self.assertRaises(ValueError, validate, dict(spec, frame=dict(spec["frame"], **change)))

    def test_identity_frame_and_measurement(self):
        spec, receipt = fixture()
        for change in (dict(task_id="bad"), dict(scope="other"), dict(artifact_sha256="z"*64),
                       dict(artifact_integrity="changed"), dict(drawing_binding=None),
                       dict(drawing_binding=dict(image_sha256="e"*64, plan_digest="a"*64))):
            self.assertRaises(ValueError, compare, spec, dict(receipt, **change))
        for change in (dict(origin=[0, 2, 3]), dict(axis=[0, 0, 1]), dict(axis=[0, 1e-15, -1]),
                       dict(offsets=[2, 0, -2]), dict(up=[0, 1, 0])):
            bad = deepcopy(receipt)
            bad["section"]["spec"].update(change)
            self.assertRaises(ValueError, compare, spec, bad)
        for change in (dict(intervals=[[1, 1]]), dict(error_mm=.002),
                       dict(uncertain=1), dict(offset=True), dict(intervals=[[0, float("nan")]])):
            bad = deepcopy(receipt)
            bad["section"]["rows"][1].update(change)
            self.assertRaises(ValueError, compare, spec, bad)
        receipt["section"]["uncertain"] = True
        self.assertRaises(ValueError, compare, spec, receipt)
