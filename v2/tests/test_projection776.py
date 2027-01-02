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
        for change in (dict(state="failed"), dict(task_id="bad"), dict(scope="other"), dict(artifact_sha256="z"*64),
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


def _window_png(ink=0, erase=()):
    """A 240 x 160 grayscale drawing, with an empty rectangular through window."""
    import struct
    import zlib

    def chunk(kind, body):
        return struct.pack(">I", len(body)) + kind + body + struct.pack(">I", zlib.crc32(kind + body))

    rows = [bytearray([255])*240 for _ in range(160)]
    for left, top, right, bottom in ((40, 30, 200, 130), (90, 60, 150, 100)):
        for y in range(top, bottom+1):
            rows[y][left] = rows[y][right] = ink
        for x in range(left, right+1):
            rows[top][x] = rows[bottom][x] = ink
    for x, y in erase:
        rows[y][x] = 255
    raw = b"".join(b"\0" + row for row in rows)
    header = struct.pack(">IIBBBBB", 240, 160, 8, 0, 0, 0, 0)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header)
            + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b""))


class ProjectionPNG(unittest.TestCase):
    def setUp(self):
        self.config = dict(crop=[10, 10, 230, 150], origin_px=[120, 80], px_per_mm=2,
                           row_pixels=[45, 80], crossings=[2, 4], view="XY",
                           min_width_px=1, clearance_px=6)
        self.data = _window_png()

    def test_registered_window_and_absolute_scan_rows(self):
        from hashlib import sha256
        from projection776 import from_png

        for view, (h, v, normal) in {"XY": (0, 1, 2), "XZ": (0, 2, 1), "YZ": (1, 2, 0)}.items():
            config = dict(self.config, view=view)
            saved = deepcopy(config)
            report = from_png(self.data, config)
            self.assertEqual(config, saved)
            self.assertIs(report["submitted"], False)
            self.assertIs(report["whole_drawing_verified"], False)
            self.assertEqual(len(report["evidence"]), 2)
            self.assertEqual(len(report["projection"]), 2)
            json.dumps(report, allow_nan=False)
            for index, spec in enumerate(report["projection"]):
                frame = validate(spec)["frame"]
                self.assertEqual(spec["image_sha256"], sha256(self.data).hexdigest())
                self.assertEqual(abs(frame["axis"][normal]), 1)
                self.assertEqual(len(frame["offsets"]), 2*config["crossings"][index])
                expected = [False, True, True, False] * (index+1)
                measured = []
                for offset, occupied in zip(frame["offsets"], spec["occupied"]):
                    point = [x+offset*d for x, d in zip(frame["origin"], frame["up"])]
                    self.assertAlmostEqual(point[v], (80-config["row_pixels"][index])/2)
                    self.assertEqual(occupied, abs(point[h]) < 40 and (index == 0 or abs(point[h]) > 15))
                    measured.append((point[h], occupied))
                self.assertEqual([b for _, b in sorted(measured)], expected)

    def test_missing_exterior_and_unexplained_thin_lines(self):
        from projection776 import from_png
        inner = dict(self.config,crop=[60,20,180,140],row_pixels=[78,80],crossings=[2,2])
        self.assertRaises(ValueError,from_png,self.data,inner)
        self.assertRaises(ValueError,from_png,self.data,dict(inner,view_span_px=[40,200]))
        self.assertRaisesRegex(ValueError,"unexplained",from_png,self.data,
                               dict(self.config,min_width_px=2))
        self.assertRaises(ValueError,from_png,self.data,dict(self.config,ignore_thin_px=[True]))

    def test_threshold_and_neighboring_rows(self):
        from projection776 import from_png

        self.assertEqual(len(from_png(_window_png(127), self.config)["projection"]), 2)
        for bad in (_window_png(128), b"not a PNG", self.data[:-12],
                    _window_png(erase=[(90, y) for y in (79, 80, 81)]),
                    _window_png(erase=[(90, 79)]), _window_png(erase=[(150, 81)])):
            self.assertRaises(ValueError, from_png, bad, self.config)

    def test_invalid_projection_config(self):
        from projection776 import from_png

        for key in self.config:
            self.assertRaises(ValueError, from_png, self.data,
                              {k: v for k, v in self.config.items() if k != key})
        for bad in (dict(extra=True), dict(view="YX"), dict(crop=[40, 10, 230, 150]),
                    dict(crop=[10, 10, 201, 150]), dict(crop=[-1, 10, 230, 150]),
                    dict(crop=[10, 10, 241, 150]), dict(origin_px=[float("nan"), 80]),
                    dict(origin_px=[120]), dict(px_per_mm=float("inf")), dict(px_per_mm=0),
                    dict(px_per_mm=True), dict(row_pixels=[45], crossings=[2]),
                    dict(row_pixels=[45, 45], crossings=[2, 2]),
                    dict(row_pixels=list(range(40, 49)), crossings=[2]*9),
                    dict(crossings=[2, 2]), dict(crossings=[2, 3]), dict(crossings=[0, 4]),
                    dict(crossings=[2]), dict(crossings=[2., 4]), dict(row_pixels=[45., 80]),
                    dict(min_width_px=0), dict(min_width_px=6), dict(min_width_px=True),
                    dict(clearance_px=3), dict(clearance_px=25), dict(clearance_px=6.)):
            with self.subTest(bad=bad):
                self.assertRaises(ValueError, from_png, self.data, dict(self.config, **bad))


class EdgeBands(unittest.TestCase):
    def setUp(self):
        from projection776 import from_png, edge_specs
        cfg = dict(crop=[10, 10, 230, 150], origin_px=[120, 80], px_per_mm=2,
                   row_pixels=[45, 80], crossings=[2, 4], view="XY",
                   min_width_px=1, clearance_px=6)
        self.scan = from_png(_window_png(), cfg)
        self.spec = edge_specs(self.scan)[0]
        self.obs = [dict(left=False, right=True, lo=-40.1, hi=-40., uncertain=False),
                    dict(left=True, right=False, lo=39.75, hi=40.25, uncertain=False)]

    def test_envelope_includes_neighbors_and_full_pixels(self):
        from projection776 import edge_specs, validate_edges
        self.scan["evidence"][0]["contours_px"][0][0] = [38, 40]
        self.scan["evidence"][0]["contours_px"][2][0] = [40, 41]
        before = deepcopy(self.scan)
        a, b = edge_specs(self.scan)
        self.assertEqual(before, self.scan)
        self.assertEqual(a["bands_mm"], [[-41.25, -39.25], [39.75, 40.25]])
        self.assertEqual(b["bands_mm"], [[-40.25, -39.75], [-15.25, -14.75],
                                         [14.75, 15.25], [39.75, 40.25]])
        self.assertEqual(validate_edges(b), b)

    def test_reject_incomplete_brackets_and_invalid_samples(self):
        from projection776 import edge_specs, validate_edges
        for run in ([34, 40], [40, 46], [41, 40], [False, 40]):
            bad = deepcopy(self.scan)
            bad["evidence"][0]["contours_px"][2][0] = run
            self.assertRaises(ValueError, edge_specs, bad)
        for change in (dict(extra=True), dict(occupied=[True, False, True, False]),
                       dict(bands_mm=[[0, 1]]), dict(bands_mm=[[-40., -40.], [39., 40.]]),
                       dict(bands_mm=[[-41., float("nan")], [39., 40.]]),
                       dict(bands_mm=[[-41., -40.], [False, 40.]]),
                       dict(frame=dict(self.spec["frame"], offsets=[-43, 0, .0001, 43]))):
            self.assertRaises(ValueError, validate_edges, dict(self.spec, **change))

    def test_residuals_and_mixed_outcomes(self):
        from projection776 import compare_edges
        before = deepcopy((self.spec, self.obs))
        report = compare_edges(self.spec, self.obs)
        self.assertEqual(report["status"], "verified")
        self.assertEqual(report["counts"], dict(verified=2, mismatch=0, uncertain=0))
        self.assertEqual(before, (self.spec, self.obs))
        for lo, hi, residual in ((-41., -40.75, [-1.25, -.5]), (-39.25, -39., [.5, 1.25])):
            measured = [dict(self.obs[0], lo=lo, hi=hi), dict(self.obs[1], lo=39.5)]
            report = compare_edges(self.spec, measured)
            self.assertEqual(report["status"], "mismatch")
            self.assertEqual(report["counts"], dict(verified=0, mismatch=1, uncertain=1))
            self.assertEqual(report["rows"][0]["signed_residual_mm"], residual)
            self.assertEqual(report["rows"][0]["min_deviation_mm"], .5)
            self.assertEqual(report["rows"][1]["min_deviation_mm"], 0.)
            json.dumps(report, allow_nan=False)

    def test_touching_unknown_and_contradicted(self):
        from projection776 import compare_edges
        for change in (dict(uncertain=True), dict(left=None), dict(right=None),
                       dict(lo=-40.5, hi=-40.25), dict(lo=-41., hi=-39.)):
            obs = [dict(self.obs[0], **change), self.obs[1]]
            self.assertEqual(compare_edges(self.spec, obs)["status"], "uncertain")
        for change in (dict(left=True), dict(right=False, left=None, uncertain=True)):
            obs = [dict(self.obs[0], **change), self.obs[1]]
            self.assertEqual(compare_edges(self.spec, obs)["status"], "mismatch")

    def test_reject_invalid_observations(self):
        from projection776 import compare_edges
        self.assertRaises(ValueError, compare_edges, self.spec, self.obs[:1])
        for change in (dict(extra=1), dict(left=0), dict(right=1), dict(uncertain=0),
                       dict(lo=-49.), dict(hi=-30.), dict(lo=-40.), dict(hi=float("inf")),
                       dict(lo=float("nan")), dict(hi=False)):
            self.assertRaises(ValueError, compare_edges, self.spec,
                              [dict(self.obs[0], **change), self.obs[1]])


class ProjectionRegistration(unittest.TestCase):
    def check_line(self, ordinate, delta, *, view=(0, 0, 1), up=(1, 0, 0), first=None):
        from projection776 import compare_edges
        frame = dict(origin=[0., ordinate, 0.], axis=list(view), up=list(up),
                     offsets=[-13., -7., 7., 13.])
        spec = dict(image_sha256="ab"*32, frame=frame, occupied=[False, True, True, False],
                    bands_mm=[[-10.25, -9.75], [9.75, 10.25]])
        hits = [dict(left=False, right=True, lo=-10+delta, hi=-9.875+delta, uncertain=False),
                dict(left=True, right=False, lo=10+delta, hi=10.125+delta, uncertain=False)]
        if first:
            hits[0].update(first)
        return dict(compare_edges(spec, hits), frame=frame, transitions=hits)

    def test_common_signed_intersection(self):
        from projection776 import registration_hint
        for delta in (1., -1.):
            checks = [self.check_line(2, delta), self.check_line(4, delta+.125)]
            saved = deepcopy(checks)
            hint, = registration_hint(checks)
            self.assertEqual(checks, saved)
            self.assertEqual(hint["kind"], "possible_projection_shift")
            self.assertEqual(hint["axis"], [1., 0., 0.])
            self.assertEqual(hint["measured_minus_drawing_mm"], [delta-.125, delta+.375])
            self.assertIs(hint["auto_apply"], False)

    def test_verified_rows_constrain_shift_and_no_shift_when_zero_possible(self):
        from projection776 import registration_hint
        checks = [self.check_line(1, .5), self.check_line(2, .5), self.check_line(3, 0.)]
        hint, = registration_hint(checks)
        self.assertEqual(hint["measured_minus_drawing_mm"], [.25, .375])
        self.assertEqual(registration_hint([self.check_line(1, 0), self.check_line(2, 0)]), [])
        self.assertEqual(registration_hint([self.check_line(1, 1), self.check_line(2, 1),
                                            self.check_line(3, 0)]), [])

    def test_bad_evidence_invalidates_whole_group(self):
        from projection776 import registration_hint
        checks = [self.check_line(1, 1.), self.check_line(2, 1.)]
        for first in (dict(left=True), dict(right=None), dict(uncertain=True),
                      dict(lo=-10., hi=-9.5), dict(lo=-11., hi=-10.75)):
            self.assertEqual(registration_hint(checks + [self.check_line(3, 1., first=first)]), [])

    def test_different_plane_or_direction_and_duplicate_lines(self):
        from projection776 import registration_hint
        first = self.check_line(1, 1.)
        self.assertEqual(registration_hint([first]), [])
        second = self.check_line(1, 1.)
        second["frame"]["origin"] = [5., 1., -2.]
        self.assertEqual(registration_hint([first, second]), [])
        for other in (dict(view=(0, 0, -1)), dict(view=(0, 1, 0)),
                      dict(up=(-1, 0, 0)), dict(up=(1, 1, 0))):
            self.assertEqual(registration_hint([first, self.check_line(2, 1., **other)]), [])
        reverse = [self.check_line(i, -1., view=(0, 0, -1)) for i in (1, 2)]
        a, b = registration_hint([first, self.check_line(2, 1.)] + reverse)
        self.assertNotEqual(a["view_axis"], b["view_axis"])
        self.assertGreater(a["measured_minus_drawing_mm"][0], 0)
        self.assertLess(b["measured_minus_drawing_mm"][1], 0)


class CrossDiagnostics(unittest.TestCase):
    def setUp(self):
        self.obs = [dict(left=False, right=True, lo=-5., hi=-3., uncertain=True),
                    dict(left=True, right=False, lo=2., hi=4., uncertain=True)]
        self.rows = [dict(offset=10., intervals=[[-4., -2.], [0., 3.]], uncertain=False, reason=""),
                     dict(offset=-2., intervals=[], uncertain=True, reason="tangent_or_boundary")]

    def test_order_shared_depth_and_opposite_sides(self):
        from projection776 import cross_diagnostics
        saved = deepcopy(self.obs)
        result = cross_diagnostics(self.obs, [(1,2.,10.), (0,-3.,-2.), (0,-3.,10.)], self.rows)
        self.assertEqual([r["boundary_mm"] for r in result], [3., None, -4.])
        self.assertEqual([r["edge"] for r in result], [2,1,1])
        self.assertEqual([r["status"] for r in result], ["witnessed","uncertain","witnessed"])
        self.assertEqual(result[1]["reason"], "tangent_or_boundary")
        self.assertEqual(saved, self.obs)

    def test_anchor_and_empty_side_conflicts(self):
        from projection776 import cross_diagnostics
        for spans, status in [([], "conflict"), ([[-6.,-1.]], "conflict"),
                              ([[-6.,-4.5],[-4.,-2.]], "conflict"),
                              ([[-3.00001,-1.]], "uncertain"), ([[-5.,-1.]], "uncertain")]:
            row = dict(self.rows[0], intervals=spans)
            result = cross_diagnostics(self.obs, [(0,-3.,10.)], [row])[0]
            self.assertEqual(result["status"], status)
            self.assertIsNone(result["boundary_mm"])

    def test_missing_or_ambiguous_link(self):
        from projection776 import cross_diagnostics
        for link in [(-1,2.,10.), (0,-3.,11.), (0,-5.,10.), (True,2.,10.)]:
            with self.assertRaises(ValueError):
                cross_diagnostics(self.obs, [link], self.rows)
        with self.assertRaises(ValueError):
            cross_diagnostics(self.obs, [(0,-3.,10.)], self.rows*2)
