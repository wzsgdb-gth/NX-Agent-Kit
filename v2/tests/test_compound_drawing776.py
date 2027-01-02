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
