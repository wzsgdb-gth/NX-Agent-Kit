# SPDX-License-Identifier: LicenseRef-NXAK-Personal-1.1
"""Synthetic drawing declarations, no NX or source images required."""
from copy import deepcopy
import hashlib
import math
import unittest

from compound_drawing776 import compile_review


def dim(name, value, *refs):
    return dict(id=name, value=value, estimated=False, refs=list(refs))


def document():
    image = hashlib.sha256(b"synthetic illustration").hexdigest()
    steps = [dict(op="box", l=20, w=12, h=5),
             dict(op="cylinder", mode="subtract", origin=[10, 6, 0], d=5, h=5)]
    dims = [dim("L", 20, [1, "l"]), dim("H", 5, [1, "h"], [2, "h"]),
            dim("X", 10, [2, "origin", 0]), dim("D", 5, [2, "d"])]
    sections = [dict(image_sha256=image, tolerance_mm=.02,
                     spec=dict(origin=[0, y, 0], axis=[1, 0, 0], up=[0, 0, 1], offsets=[2]),
                     rows=[dict(offset=2, intervals=[[0, 20]], estimated=False, evidence_id="A."+str(y))])
                for y in (2, 10)]
    return dict(image_sha256=image, drawing=dict(title="Plate", units="mm", dimensions=dims),
                compound=dict(steps=steps, expected_mm3=1200-31.25*math.pi), section_matrix=sections)


class Review(unittest.TestCase):
    def test_declared_only(self):
        doc = document()
        before = deepcopy(doc)
        steps, summary, candidate = compile_review(doc)
        self.assertEqual(doc, before)
        self.assertEqual(steps, doc["compound"]["steps"])
        self.assertEqual(summary["operations"], 2)
        self.assertEqual(summary["title"], "Plate")
        self.assertEqual(summary["image_sha256"], doc["image_sha256"])
        self.assertTrue(candidate["ready"])
        self.assertEqual(candidate["scope"], "declared_dimensions_and_sections")
        self.assertFalse(candidate["submitted"] or candidate["drawing_verified"] or candidate["execution_verified"])
        self.assertEqual(candidate["submit_arguments"], dict(shape="compound", params=before["compound"]))
        steps.clear()
        doc["compound"]["steps"].clear()
        self.assertEqual(candidate["submit_arguments"]["params"], before["compound"])

    def test_section_cone_thread(self):
        doc = document()
        doc["compound"]["steps"][0] = dict(op="section_prism", axis="Z", lo=0, hi=5,
                                           vertices=[[0, 0], [20, 0], [20, 12], [0, 12]])
        doc["compound"]["steps"].extend([
            dict(op="symbolic_thread", origin=[10, 6, 0], axis=[0, 0, 1], major=6,
                 minor=5, pitch=1, internal=True),
            dict(op="cone", d1=2, d2=1, h=3, origin=[3, 6, 5], mode="unite")])
        doc["compound"]["expected_mm3"] += 1.75*math.pi
        doc["drawing"]["dimensions"] = [dim("L", 20, [1, "vertices", 1, 0]),
                                        dim("D", 5, [1, "hi"], [2, "d"], [3, "minor"]),
                                        dim("P", 1, [3, "pitch"]), dim("base", 2, [4, "d1"])]
        self.assertEqual(compile_review(doc)[1]["operations"], 4)

    def test_forbid_nonlength_and_invalid_paths(self):
        for ref, value in (([2, "dir", 2], 1), ([2, "origin", True], 6),
                           ([2, "origin", -2], 6), ([2, "origin", 1.0], 6),
                           ([2, "origin", 3], 6), ([1, "l", 0], 20), ([2, "origin"], 6),
                           ([0, "d"], 5), ([True, "w"], 12), ([3, "d"], 5),
                           ([1, "w"], 12.000000001), ([1, "h"], 5), ([1, []], 5)):
            doc = document()
            doc["compound"]["steps"][1]["dir"] = [0, 0, 1]
            doc["drawing"]["dimensions"].append(dim("extra", value, ref))
            with self.subTest(ref=ref), self.assertRaises(ValueError):
                compile_review(doc)

    def test_bad_coverage(self):
        for other in ([], [dim("zero", 0, [2, "origin", 2])], [dim("L", 5, [2, "d"])]):
            doc = document()
            doc["drawing"]["dimensions"] = [dim("L", 20, [1, "l"])] + other
            with self.assertRaises(ValueError):
                compile_review(doc)

    def test_untrusted_fields(self):
        for path, value in [
                (["verified"], True), (["drawing", "units"], "cm"), (["drawing", "title"], "  "),
                (["drawing", "dimensions", 0, "source"], "unknown"),
                (["drawing", "dimensions", 0, "estimated"], True),
                (["drawing", "dimensions", 0, "estimated"], 0),
                (["compound", "steps", 0, "w"], False), (["compound", "steps", 1, "d"], -5),
                (["compound", "steps", 1, "mode"], "merge"), (["compound", "payload"], 2),
                (["compound", "expected_mm3"], math.inf), (["compound", "expected_mm3"], math.nan),
                (["section_matrix", 1, "rows", 0, "estimated"], True),
                (["section_matrix", 1, "rows", 0, "intervals"], []),
                (["section_matrix", 0, "image_sha256"], "1"*64),
                (["section_matrix", 0, "spec", "origin", 1], 10),
                (["image_sha256"], "2"*64), (["section_matrix"], [])]:
            doc = document()
            dest = doc
            for key in path[:-1]:
                dest = dest[key]
            dest[path[-1]] = value
            with self.subTest(path=path), self.assertRaises(ValueError):
                compile_review(doc)

    def test_digest_placeholders(self):
        for image in ("0"*64, "f"*64, hashlib.sha256(b"").hexdigest()):
            doc = document()
            doc["image_sha256"] = image
            for section in doc["section_matrix"]:
                section["image_sha256"] = image
            with self.assertRaises(ValueError):
                compile_review(doc)

    def test_circle_count_or_angle(self):
        for field, value in (("count", 3), ("start_deg", 30)):
            doc = document()
            doc["compound"]["steps"][1] = dict(op="circle", count=3, start_deg=30, x=10, y=6,
                                               top=5, depth=5, through=True, d=1, radius=4)
            doc["compound"]["expected_mm3"] = 1200-3.75*math.pi
            doc["drawing"]["dimensions"] = [dim("L", 20, [1, "l"]), dim("D", 1, [2, "d"])]
            compile_review(doc)
            doc["drawing"]["dimensions"].append(dim("extra", value, [2, field]))
            with self.assertRaises(ValueError):
                compile_review(doc)


class SewnReview(unittest.TestCase):
    """Synthetic image binding and independent sampled sections, no NX calls."""

    def setUp(self):
        import base64
        import json
        import struct
        import zlib
        import drawing_mcp771
        from tests.test_sew_plan776 import curved_box

        def chunk(name, data):
            return (struct.pack(">I", len(data))+name+data+
                    struct.pack(">I", zlib.crc32(name+data)))

        # A real PNG byte stream, not evidence of automated interpretation.
        self.image = (b"\x89PNG\r\n\x1a\n" +
                      chunk(b"IHDR", struct.pack(">IIBBBBB", 20, 12, 8, 0, 0, 0, 0)) +
                      chunk(b"IDAT", zlib.compress((b"\0"+b"\xff"*20)*12)) +
                      chunk(b"IEND", b""))
        self.encoded = base64.b64encode(self.image).decode("ascii")
        self.sha = hashlib.sha256(self.image).hexdigest()
        self.assumptions = ["Quadratic cap interpolated between sections", "Unmarked radii omitted"]
        self.doc = dict(drawing=dict(title="Cap", units="mm", assumptions=list(self.assumptions)),
                        section_matrix=document()["section_matrix"], image_sha256=self.sha,
                        surface_sew=curved_box())
        for section in self.doc["section_matrix"]:
            section["image_sha256"] = self.sha
        self.session = drawing_mcp771.Session()
        self.raw = json.dumps(self.doc)

    def test_scan_registered_png_does_not_authorize_or_change_plan(self):
        import hashlib
        import base64
        import json
        from tests.test_projection776 import _window_png
        data = _window_png()
        sha = hashlib.sha256(data).hexdigest()
        self.doc["image_sha256"] = sha
        for section in self.doc["section_matrix"]:
            section["image_sha256"] = sha
        raw = json.dumps(self.doc)
        encoded = base64.b64encode(data).decode()
        plain = self.session.review(raw,image_base64=encoded)
        scan = dict(crop=[10,10,230,150],origin_px=[120,80],px_per_mm=2,row_pixels=[45,80],
                    crossings=[2,4],view="XY",min_width_px=1,clearance_px=6)
        report = self.session.review(raw,image_base64=encoded,projection_scan=scan)
        proposed = report.pop("projection_samples")
        self.assertEqual(plain,report)
        self.assertEqual(proposed["image_sha256"],sha)
        self.assertTrue(proposed["requires_review"])
        self.assertFalse(proposed["whole_drawing_verified"])
        self.assertIsNone(self.session.pending)
        with self.assertRaises(ValueError):
            self.session.review(raw,image_base64=encoded,projection_scan=dict(scan,crossings=[2,2]))
        import background
        import background_shapes
        views = dict(views=[dict(scan,view=v) for v in ("XY","XZ","YZ")])
        sealed = self.session.review(raw,image_base64=encoded,projection_scan=views)
        samples = sealed["projection_samples"]
        self.assertEqual(len(samples["edge_projection"]),6)
        self.assertEqual(background_shapes.digest(samples["edge_projection"]),samples["edge_sha256"])
        self.assertEqual(json.loads(sealed["drawing_json"])["projection_sha256"],samples["edge_sha256"])
        self.assertNotEqual(plain["digest"],sealed["digest"])
        req = sealed["background"]["submit_arguments"]
        binding,_=background.bind_drawing(req,sealed["drawing_json"],sealed["digest"])
        self.assertEqual(binding["plan_digest"],sealed["digest"])
        self.assertEqual(sealed,self.session.review(sealed["drawing_json"],image_base64=encoded,
                                                    projection_scan=views))
        for invalid in (None,dict(views=[scan,scan]),dict(views=[scan])):
            with self.assertRaises(ValueError):
                self.session.review(sealed["drawing_json"],image_base64=encoded,projection_scan=invalid)
        with self.assertRaises(ValueError):
            background.bind_drawing(req,raw,sealed["digest"])

    def test_sewn_review_preserves_assumptions_and_binds_backend(self):
        import background
        import json
        from drawing_review775 import _sewn
        steps, summary, candidate = _sewn(self.doc)
        self.assertEqual(steps, [])
        self.assertEqual(summary["assumptions"], self.assumptions)
        self.assertTrue(candidate["ready"])
        self.assertEqual(candidate["scope"], "estimated_surface_and_sections")
        self.assertFalse(candidate["drawing_verified"] or candidate["execution_verified"] or candidate["submitted"])
        summary["assumptions"].clear()
        candidate["submit_arguments"]["params"]["sheets"].clear()
        self.assertEqual(json.loads(self.raw), self.doc)
        report = self.session.review(self.raw, image_base64=self.encoded)
        self.assertTrue(report["image_bound"] and report["reviewed"] and report["background_only"])
        self.assertFalse(report["submitted"] or report["nx_executed"] or report["whole_drawing_verified"])
        self.assertEqual(report["assumptions"], self.assumptions)
        self.assertEqual((report["sheet_count"], report["section_count"]), (6, 2))
        self.assertAlmostEqual(report["estimated_mm3"], 1280)
        self.assertEqual(json.loads(report["drawing_json"]), self.doc)
        self.assertNotIn(self.encoded, json.dumps(report))
        args = report["background"]["submit_arguments"]
        self.assertEqual(args, dict(shape="surface_sew", params=self.doc["surface_sew"]))
        binding, actual = background.bind_drawing(args, report["drawing_json"], report["digest"])
        self.assertEqual(actual, args)
        self.assertEqual(binding, dict(image_sha256=self.sha, plan_digest=report["digest"]))
        self.assertEqual(report["digest"], report["background"]["plan_digest"])
        modified = deepcopy(args)
        modified["params"]["tolerance_mm"] = .002
        with self.assertRaises(ValueError):
            background.bind_drawing(modified, self.raw, report["digest"])
        self.doc["drawing"]["assumptions"].reverse()
        changed = json.dumps(self.doc)
        second = self.session.review(changed, image_base64=self.encoded)
        self.assertNotEqual(second["digest"], report["digest"])
        with self.assertRaises(ValueError):
            background.bind_drawing(args, changed, report["digest"])

    def test_sewn_requires_source_and_no_live_ticket_even_for_startup_image(self):
        import drawing_mcp771
        import json
        with self.assertRaises(ValueError):
            self.session.review(self.raw)
        self.session.image = drawing_mcp771.image_bytes(self.image)
        self.session.pending = ("stale",)
        self.session.prepared = ("stale",)
        report = self.session.review(self.raw)
        self.assertTrue(report["background_only"])
        self.assertIsNone(self.session.pending)
        self.assertIsNone(self.session.prepared)
        with self.assertRaises(ValueError):
            self.session.prepare(report["digest"], 123)
        with self.assertRaises(ValueError):
            self.session.submit(report["digest"])
        with self.assertRaises(ValueError):
            self.session.review(self.raw, image_base64=self.encoded)
        foreign = hashlib.sha256(b"another attachment").hexdigest()
        self.doc["image_sha256"] = foreign
        for section in self.doc["section_matrix"]:
            section["image_sha256"] = foreign
        with self.assertRaises(ValueError):
            self.session.review(json.dumps(self.doc))

    def test_sewn_strict_review_rejects_unverified_claims(self):
        import json
        other = hashlib.sha256(b"second source").hexdigest()
        for path, value in (
                (["drawing", "assumptions"], []), (["drawing", "assumptions"], [" "]),
                (["drawing", "assumptions"], ["yes"]*33), (["drawing", "assumptions"], [False]),
                (["drawing", "units"], "cm"), (["drawing", "verified"], True),
                (["surface_sew", "expected_mm3"], 1200),
                (["section_matrix", 1, "image_sha256"], other),
                (["section_matrix", 0, "rows", 0, "estimated"], True),
                (["section_matrix", 0, "rows", 0, "intervals"], []),
                (["section_matrix", 1, "spec", "origin", 1], 2),
                (["compound"], document()["compound"]), (["reference_views"], {})):
            doc = deepcopy(self.doc)
            dest = doc
            for key in path[:-1]:
                dest = dest[key]
            dest[path[-1]] = value
            with self.subTest(path=path, value=value), self.assertRaises(ValueError):
                self.session.review(json.dumps(doc), batch_repair=True, image_base64=self.encoded)
        for section in self.doc["section_matrix"]:
            section["image_sha256"] = other
        with self.assertRaises(ValueError):
            self.session.review(json.dumps(self.doc), image_base64=self.encoded)
        self.assertIsNone(self.session.pending)

    def test_sewn_rejects_nested_params_before_copy(self):
        import json
        for key in (None, "sheets"):
            doc = deepcopy(self.doc)
            target = doc if key is None else doc["surface_sew"]
            field = key or "surface_sew"
            for _ in range(600):
                target[field] = [target[field]]
            with self.subTest(key=key), self.assertRaises(ValueError):
                self.session.review(json.dumps(doc), image_base64=self.encoded)

    def test_sewn_padding_cannot_replace_unique_material_lines(self):
        import json

        def section(offsets, reverse=False):
            spec = dict(origin=[20 if reverse else 0,0,2], axis=[-1 if reverse else 1,0,0],
                        up=[0,1,0], offsets=offsets)
            rows = [dict(offset=y, evidence_id="line."+str(y), estimated=False,
                         intervals=[[0,20]] if y < 12 else []) for y in offsets]
            return dict(spec=spec, image_sha256=self.sha, tolerance_mm=.01, rows=rows)

        for a, b in (([3], [3,30]), ([3,4], [3,30]), ([3,30], [3,4])):
            self.doc["section_matrix"] = [section(a), section(b, True)]
            with self.subTest(a=a, b=b), self.assertRaisesRegex(ValueError, "unique nonempty"):
                self.session.review(json.dumps(self.doc), image_base64=self.encoded)
        self.doc["section_matrix"] = [section([3,4]), section([3,6,30], True)]
        report = self.session.review(json.dumps(self.doc), image_base64=self.encoded)
        self.assertTrue(report["background"]["ready"])

    def test_sewn_inline_source_digest_injected_into_normalized_document(self):
        import json
        import background
        del self.doc["image_sha256"]
        report = self.session.review(json.dumps(self.doc), image_base64=self.encoded)
        self.assertEqual(json.loads(report["drawing_json"])["image_sha256"], self.sha)
        args = report["background"]["submit_arguments"]
        binding, _ = background.bind_drawing(args, report["drawing_json"], report["digest"])
        self.assertEqual(binding["image_sha256"], self.sha)
