# SPDX-License-Identifier: LicenseRef-NXAK-Personal-1.1
from copy import deepcopy
from itertools import product
from unittest import TestCase

import views775


def view(width, height, circles):
    return dict(bounds_mm=[0, 0, width, height], circles_mm=circles,
                points_mm=[[0,0], [width,height], [width,0], [0,height]])


class ProjectionTests(TestCase):
    def setUp(self):
        self.views = dict(top=view(80, 40, [[22,14,6]]), front=view(80, 12, [[10,6,4]]),
                          right=view(40, 12, [[30,4,2]]))
        self.e = dict(body_count=1, bounds_mm=[0,0,0,80,40,12],
                      vertices_mm=list(product((0,80),(0,40),(0,12))),
                      holes=[dict(axis="X", center=[30,4], diameter=2, start=0, end=16),
                             dict(axis="X", center=[30,4], diameter=2, start=64, end=80),
                             dict(axis="Z", center=[22,14], diameter=6, start=0, end=12),
                             dict(axis="Y", center=[10,6], diameter=4, start=0, end=40)])

    def check(self):
        return views775.compare(self.views, self.e)

    def test_shuffled_views_split_bore(self):
        saved = deepcopy((self.views,self.e))
        result = self.check()
        self.assertTrue(result["verified"], result)
        self.assertFalse(result["image_verified"])
        self.assertEqual(result["per_view"]["right"]["circles_mm"]["matched"], 1)
        self.assertEqual(saved,(self.views,self.e))

    def test_no_empty(self):
        self.e["holes"] = []
        self.e["vertices_mm"] = []
        for v in self.views.values():
            v.update(points_mm=[], circles_mm=[])
        self.assertFalse(self.check()["verified"])
        with self.assertRaises(ValueError):
            views775.validate(self.views)

    def test_duplicate_reference(self):
        self.views["top"]["points_mm"].append([0,0])
        self.assertFalse(self.check()["verified"])

    def test_bounds_and_missing_view(self):
        self.e["bounds_mm"][4] += .02
        self.assertFalse(self.check()["verified"])
        del self.views["right"]
        self.assertFalse(self.check()["verified"])

    def test_missing_or_malformed(self):
        for key in self.e:
            data = deepcopy(self.e)
            del data[key]
            self.assertFalse(views775.compare(self.views, data)["ok"])
        for item in (True, float("nan"), 10**500, {}, []):
            self.e["holes"][0]["diameter"] = item
            self.assertFalse(self.check()["ok"])

    def test_moved_and_extra(self):
        self.e["holes"][2]["center"][0] += .01
        self.assertTrue(self.check()["ok"])
        self.e["holes"][2]["center"][0] += .001
        result = self.check()["per_view"]["top"]["circles_mm"]
        self.assertAlmostEqual(result["missing"][0]["error_mm"], .011)
        self.assertEqual(len(result["unexpected"]), 1)

    def test_one_to_one(self):
        m = views775._compare_set([[0,0],[.01,0]], [[.001,0],[-.005,0]])
        self.assertEqual(m["matched"], 2)
        self.assertEqual(views775._compare_set([[0,0],[.01,0]],[[.001,0]])["matched"], 1)

    def test_segment_order_and_connectivity(self):
        self.views["top"]["segments_mm"] = [[0,0,80,0],[80,40,0,40]]
        self.e["edges_mm"] = [[80,0,12,0,0,12],[80,0,0,0,0,0],[80,0,0,80,0,12],
                              [0,40,0,80,40,0]]
        self.assertTrue(self.check()["ok"])
        self.e["edges_mm"][-1] = [0,40,0,80,0,0]
        self.assertFalse(self.check()["ok"])
        del self.e["edges_mm"]
        self.assertFalse(self.check()["ok"])

    def test_inclined_axis(self):
        self.e["holes"].append(dict(point=[40,14,6],direction=[-1,0,-2],
                                    diameter=4,start_z=0,end_z=12))
        self.assertFalse(self.check()["ok"])
        self.views["top"]["axes_mm"] = [[37,14,43,14,4]]
        self.views["front"]["axes_mm"] = [[37,0,43,12,4]]
        self.assertFalse(self.check()["ok"])
        self.views["right"]["axes_mm"] = [[14,0,14,12,4]]
        self.assertTrue(self.check()["ok"])
        self.views["front"]["axes_mm"][0][2] += 1
        self.assertFalse(self.check()["ok"])

    def test_mismatched_plane_extents(self):
        self.views["front"]["bounds_mm"][2] += 10
        with self.assertRaisesRegex(ValueError,"inconsistent"):
            views775.validate(self.views)

    def test_vertical_axis_as_circle(self):
        self.e["holes"][2] = dict(point=[22,14,26], direction=[0,0,-1],diameter=6,start_z=0,end_z=12)
        self.assertTrue(self.check()["ok"])
