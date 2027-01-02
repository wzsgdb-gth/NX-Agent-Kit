# SPDX-License-Identifier: LicenseRef-NXAK-Personal-1.1
"""Offline, synthetic section readings, not live NX acceptance."""
from copy import deepcopy
from unittest import TestCase

from section_compare776 import compare, validate_expected


def fixture():
    spec = dict(origin=[0., 0., 0.], axis=[1., 0., 0.], up=[0., 1., 0.], offsets=[-1., 1.])
    expected = dict(spec=deepcopy(spec), image_sha256="a"*64, tolerance_mm=.02, rows=[
        dict(offset=-1., intervals=[[-10., -3.], [3., 10.]], evidence_id="剖面A.1", estimated=False),
        dict(offset=1., intervals=[], evidence_id="A-A.2", estimated=False)])
    result = dict(method="uf_trace_bidirectional", units="mm", tolerance_mm=.0001,
                  spec=deepcopy(spec), uncertain=False, max_error_mm=0., rows=[
                      dict(offset=-1., intervals=[[-10., -3.], [3., 10.]], uncertain=False,
                           reason="", error_mm=0.),
                      dict(offset=1., intervals=[], uncertain=False, reason="", error_mm=0.)])
    return spec, result, expected


class CompareSection(TestCase):
    def test_scope_and_signed_errors(self):
        s, r, e = fixture()
        r["rows"][0]["intervals"][0] = [-9.99, -2.99]
        reading = compare(s, r, e)
        self.assertTrue(reading["verified"])
        self.assertEqual(reading["scope"], "sampled_material_intervals")
        self.assertNotIn("drawing_verified", reading)
        row = reading["rows"][0]
        self.assertEqual(row["missing_intervals"], [[-10., -9.99]])
        self.assertEqual(row["extra_intervals"], [[-3., -2.99]])
        self.assertAlmostEqual(row["boundary_errors_mm"][0][0], .01)
        self.assertAlmostEqual(reading["max_boundary_error_mm"], .01)
        e["rows"][0]["tolerance_mm"] = .005
        self.assertEqual(compare(s, r, e)["status"], "mismatch")

    def test_inclusive_tolerance(self):
        s, r, e = fixture()
        r["rows"][0]["intervals"][0][1] = -2.98
        self.assertTrue(compare(s, r, e)["verified"])
        r["rows"][0]["intervals"][0][1] = -2.979999999
        self.assertEqual(compare(s, r, e)["status"], "mismatch")

    def test_extra_and_missing_material(self):
        s, r, e = fixture()
        r["rows"][0]["intervals"] = [[-11., -9.], [-5., 4.], [8., 11.]]
        reading = compare(s, r, e)
        row = reading["rows"][0]
        self.assertFalse(reading["verified"])
        self.assertEqual(row["reason"], "interval_count")
        self.assertIsNone(row["boundary_errors_mm"])
        self.assertEqual(row["missing_intervals"], [[-9., -5.], [4., 8.]])
        self.assertEqual(row["extra_intervals"], [[-11., -10.], [-3., 3.], [10., 11.]])
        self.assertEqual((row["missing_mm"], row["extra_mm"]), (8., 8.))

    def test_no_verified_estimates_or_boundary_contacts(self):
        s, r, e = fixture()
        e["rows"][0]["estimated"] = True
        report = compare(s, r, e)
        self.assertEqual(report["status"], "uncertain")
        self.assertFalse(report["verified"])
        self.assertEqual(report["rows"][0]["reason"], "estimated")
        r["rows"][1].update(uncertain=True, reason="tangent_or_boundary", error_mm=None)
        r["uncertain"] = True
        report = compare(s, r, e)
        self.assertEqual(report["counts"]["uncertain"], 2)
        self.assertIsNone(report["rows"][1]["missing_intervals"])
        self.assertIsNone(report["rows"][1]["extra_mm"])
        e["rows"][0]["estimated"] = False
        r["rows"][0]["intervals"] = []
        report = compare(s, r, e)
        self.assertEqual(report["status"], "mismatch")
        self.assertTrue(report["uncertain"])

    def test_probe_residual_straddles_tolerance(self):
        s, r, e = fixture()
        r["rows"][0]["intervals"][0][0] = -9.98001
        r["max_error_mm"] = r["rows"][0]["error_mm"] = .00002
        row = compare(s, r, e)["rows"][0]
        self.assertFalse(row["verified"])
        self.assertEqual(row["reason"], "probe_error_at_limit")

    def test_all_empty_requires_material_evidence(self):
        s, r, e = fixture()
        self.assertTrue(compare(s, r, e)["any_material_evidence"])
        r["rows"][0]["intervals"] = []
        report = compare(s, r, e)
        self.assertFalse(report["any_material_evidence"])
        self.assertEqual(report["status"], "mismatch")
        e["rows"][0]["intervals"] = []
        report = compare(s, r, e)
        self.assertFalse(report["any_material_evidence"])
        self.assertFalse(report["verified"])
        self.assertTrue(report["uncertain"])
        self.assertEqual(report["status"], "uncertain")
        self.assertEqual(report["counts"]["verified"], 2)

    def test_rejects_unbound_or_unordered_inputs(self):
        for path, key, value in [
            ([], "image_sha256", "0"*64), ([], "image_sha256", "f"*64),
            ([], "image_sha256", "q"*64), ([], "tolerance_mm", float("nan")),
            ([], "rows", []), (["spec"], "up", [0., -1., 0.]),
            (["spec"], "origin", [0., 0., 2.]), (["rows", 0], "estimated", 0),
            (["rows", 0], "evidence_id", ""), (["rows", 0], "offset", 1.),
            (["rows", 0], "intervals", [[-1., True]]), (["rows", 1], "tolerance_mm", .1),
            (["rows", 0], "intervals", [[0., 5.], [4., 8.]]),
            (["rows", 0], "intervals", [[0., 1.]]*33),
        ]:
            s, r, e = fixture()
            target = e
            for node in path:
                target = target[node]
            target[key] = value
            with self.subTest(key=key, value=value), self.assertRaises(ValueError):
                validate_expected(s, e)
        s, r, e = fixture()
        r["rows"][0]["offset"] = 10.
        with self.assertRaises(ValueError):
            compare(s, r, e)
