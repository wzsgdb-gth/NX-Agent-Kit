# SPDX-License-Identifier: LicenseRef-NXAK-Personal-1.1
import copy
import json
from pathlib import Path
import unittest

import angled775
import drawing_review775 as review
from multifix775 import suggest


def sample():
    """Three through bores, independent landmarks in different orders."""
    doc = json.loads((Path(__file__).resolve().parents[1]/"examples"/"angled775.json").read_text("utf8"))
    holes = doc["angled"]["holes"]
    holes[0]["top"][0] = 27
    holes.extend([dict(bottom=[48, 15], top=[52, 20], diameter=5),
                  dict(bottom=[66, 20], top=[66, 20], diameter=4)])
    views = doc["reference_views"]
    views["top"]["axes_mm"].insert(0, [48, 15, 52, 20, 6])
    views["front"]["axes_mm"].append([48, 0, 52, 12, 6])
    views["right"]["axes_mm"].append([15, 0, 20, 12, 6])
    views["top"]["circles_mm"].append([65, 20, 4])
    return doc


def vertical():
    doc = sample()
    doc["angled"]["holes"] = [dict(bottom=[x, 16], top=[x, 16], diameter=2) for x in (20, 24)]
    for view in doc["reference_views"].values():
        del view["axes_mm"]
    doc["reference_views"]["top"]["circles_mm"] = [[20, 16, 2], [28, 16, 3]]
    return doc


class ThroughBores(unittest.TestCase):
    def test_review_only(self):
        doc = sample()
        original = copy.deepcopy(doc)
        result = suggest(doc)
        self.assertEqual(doc, original)
        self.assertTrue(result["requires_review"])
        self.assertFalse(result["submitted"] or result["nx_executed"])
        self.assertEqual([(c["hole"], c["field"]) for c in result["changes"]],
                         [(1, "top"), (2, "diameter"), (3, "bottom"), (3, "top")])
        fixed = result["candidate_document"]
        self.assertEqual(fixed["reference_views"], doc["reference_views"])
        model, digest = review.split(fixed)
        self.assertEqual(result["candidate_digest"], digest)
        self.assertTrue(review.projected_check(fixed, angled775.candidate(model))["verified"])
        self.assertIsNone(suggest(fixed))

    def test_unique_global_match(self):
        doc = vertical()
        self.assertEqual(suggest(doc)["candidate_document"]["angled"]["holes"][1]["top"], [28, 16])
        doc["reference_views"]["top"]["circles_mm"][1][0] = 25
        self.assertIsNone(suggest(doc))

    def test_preserve_dimension_and_expression(self):
        doc = sample()
        hole = doc["angled"]["holes"][0]
        doc["drawing"]["dimensions"]["Y"] = dict(mm=18, view="XY", source="marked")
        hole["top"][1] = "$Y"
        hole["bottom"][0] = ["add", "$t", 8]
        fixed = suggest(doc)["candidate_document"]["angled"]["holes"][0]
        self.assertEqual(fixed["top"], [26, "$Y"])
        self.assertEqual(fixed["bottom"], hole["bottom"])
        doc["drawing"]["dimensions"]["Y"]["mm"] = 19
        self.assertIsNone(suggest(doc))
        doc["drawing"]["dimensions"]["Y"]["mm"] = 18
        hole["bottom"][0][2] = 9
        self.assertIsNone(suggest(doc))

    def test_inconsistent_views(self):
        for side, key, k in (("front", "axes_mm", 4), ("right", "axes_mm", 2),
                             ("top", "points_mm", 0), ("right", "points_mm", 1)):
            doc = sample()
            doc["reference_views"][side][key][0][k] += 1
            self.assertIsNone(suggest(doc))
        doc = sample()
        doc["reference_views"]["right"]["axes_mm"].pop()
        self.assertIsNone(suggest(doc))

    def test_bad_input(self):
        for doc in (None, {}, {"angled": []}, {"angled": {"holes": [None, None]}}):
            self.assertIsNone(suggest(doc))
        for change in (dict(top=[32, 18]), dict(diameter=12), dict(entry="top", depth=6),
                       dict(top=[True, 18]), dict(diameter=float("nan"))):
            doc = sample()
            doc["angled"]["holes"][0].update(change)
            self.assertIsNone(suggest(doc))

    def test_no_side_ambiguity(self):
        doc = sample()
        doc["reference_views"]["right"]["axes_mm"][1][2] = 18.005
        doc["reference_views"]["top"]["axes_mm"][0][3] = 18.005
        self.assertIsNone(suggest(doc))

class OutlineCorrections(unittest.TestCase):
    def setUp(self):
        self.d = sample()
        self.d["angled"]["holes"] = []
        views = self.d["reference_views"]
        for view in views.values():
            view["axes_mm"] = []
            view["circles_mm"] = []
        vertices = views["top"]["points_mm"]
        views["top"]["segments_mm"] = [p+q for p,q in zip(vertices,vertices[1:]+vertices[:1])]
        self.d["angled"]["vertices"][3][0] += 2
        self.d["angled"]["vertices"][5][1] -= 1

    def test_independent_segments(self):
        from multifix775 import outline
        before = copy.deepcopy(self.d)
        fix = outline(self.d)
        self.assertEqual(self.d,before)
        self.assertEqual(len(fix["changes"]),2)
        self.assertFalse(fix["submitted"])
        self.assertIsNone(outline(fix["candidate_document"]))
        self.d["reference_views"]["front"]["points_mm"][4][0] += 1
        self.assertIsNone(outline(self.d))

    def test_missing_and_ambiguous(self):
        from multifix775 import outline
        self.d["angled"]["vertices"][3][0] += 5
        self.assertIsNone(outline(self.d))
        self.d["angled"]["vertices"][3][0] -= 5
        del self.d["reference_views"]["top"]["segments_mm"]
        self.assertIsNone(outline(self.d))
