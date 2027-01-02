# SPDX-License-Identifier: LicenseRef-NXAK-Personal-1.1
"""Analytic fixtures. No images, models or NX sessions."""
import math
from unittest import TestCase

from outline776 import describe
import section776


BOX = [[0,0], [10,0], [10,10], [0,10]]
CAP = [[0,0], [10,0], [10,10,15,5], [0,10]]

# 270-degree arc from (5,0) to (0,-5), then two radii.
MAJOR = [[5,0], [0,-5,-5,0], [0,0]]


class Outline(TestCase):
    def reject(self, vertices, holes=()):
        with self.subTest(points=vertices, holes=holes), self.assertRaises(ValueError):
            describe(vertices, holes)

    def test_area_bounds_and_clearance(self):
        result = describe(BOX, [[2,4,1],[7,4,1.5]])
        self.assertEqual(result["bounds"], [0,0,10,10])
        self.assertEqual(result["area_mm2"], 100)
        self.assertAlmostEqual(result["net_area_mm2"], 100-3.25*math.pi)
        self.assertEqual(result["perimeter_mm"], 40)
        self.assertEqual(result["orientation"], "ccw")
        self.assertEqual(result["hole_margins_mm"], [1,1.5])
        self.assertEqual(result["min_edge_margin_mm"], 1)
        self.assertEqual(result["min_hole_gap_mm"], 2.5)
        reverse = describe(BOX[::-1])
        self.assertEqual(reverse["orientation"], "cw")
        self.assertIsNone(reverse["min_hole_gap_mm"])
        self.assertIsNone(reverse["min_edge_margin_mm"])

    def test_round_cap_and_grazing(self):
        result = describe(CAP, [[12,5,2]])
        self.assertEqual(result["bounds"], [0,0,15,10])
        self.assertAlmostEqual(result["area_mm2"], 100+12.5*math.pi)
        self.assertAlmostEqual(result["perimeter_mm"], 30+5*math.pi)
        self.assertEqual(result["min_edge_margin_mm"], 1)
        self.reject(CAP, [[12,5,3]])
        self.reject(CAP, [[14,1,.1]])
        self.reject(CAP, [[18,5,1]])

    def test_major_and_reverse(self):
        for v, sign in ((MAJOR, "ccw"), ([[0,-5],[5,0,-5,0],[0,0]], "cw")):
            result = describe(v, [[-2,0,1]])
            self.assertEqual(result["orientation"], sign)
            self.assertAlmostEqual(result["area_mm2"], 18.75*math.pi)
            self.assertAlmostEqual(result["min_edge_margin_mm"], 1)
            self.assertEqual(result["bounds"], [-5,-5,5,5])
            self.assertAlmostEqual(result["perimeter_mm"], 10+7.5*math.pi)
            self.reject(v, [[1,-1,.1]])
            self.reject(v, [[-3,-3,1]])

    def test_arcs_not_sampled_extrema(self):
        v = [[0,0], [6,0,1,3], [6,-4], [0,-4]]
        result = describe(v)
        r = math.sqrt(9+4/9)
        for actual, expected in zip(result["bounds"], [3-r,-4,3+r,2/3+r]):
            self.assertAlmostEqual(actual, expected)
        self.assertAlmostEqual(result["area_mm2"], section776.volume(
            dict(axis="Z", vertices=v, lo=0, hi=1)))

    def test_concave_and_reentrant(self):
        notch = [[0,0],[10,0],[10,10],[8,10],[2,10,5,7],[0,10]]
        self.reject(notch, [[5,9,.5]])
        self.reject(notch, [[5,6,1]])
        report = describe(notch, [[5,5,1],[1,7,.25]])
        self.assertAlmostEqual(report["area_mm2"], 100-4.5*math.pi)
        self.assertAlmostEqual(report["hole_margins_mm"][0], 1)
        l_shape = [[0,0],[10,0],[10,3],[4,3],[4,10],[0,10]]
        self.reject(l_shape, [[7,6,1]])
        self.assertEqual(describe(l_shape, [[2,3,1]])["min_edge_margin_mm"], 1)

    def test_distinct_tangent_boundaries_rejected(self):
        self.reject([[0,0],[10,0],[10,4],[0,4,5,0]])
        self.reject([[0,0],[10,0],[10,4],[0,4,5,-1]])
        self.reject([[0,0],[10,0,5,2],[10,4],[0,4,5,2]])
        self.reject([[0,0],[10,0,5,3],[10,4],[0,4,5,1]])
        ok = [[0,0],[10,0,5,1],[10,4],[0,4,5,3]]
        self.assertAlmostEqual(describe(ok, [[5,2,.5]])["min_edge_margin_mm"], .5)

    def test_coincident_arcs(self):
        # Two ordered quarters meet tangentially on the same circle.
        semi = [[5,0],[0,5,3,4],[-5,0,-3,4]]
        self.assertAlmostEqual(describe(semi)["area_mm2"], 12.5*math.pi)
        self.reject([[5,0],[0,5,3,4],[3,4,4,3],[0,0]])
        self.reject([[5,0],[0,-5,-5,0],[0,5,5,0],[0,0]])

    def test_backtracking_and_contact(self):
        self.reject([[0,0],[10,0],[5,0],[0,10]])
        self.reject([[0,0],[10,10],[10,0],[0,10]])
        self.reject([[0,0],[10,0],[10,10],[5,0],[0,10]])
        self.reject([[0,0],[10,0],[10,10,5,5],[0,10]])
        self.reject([[0,0],[10,0],[10,10],[10.0001,10],[0,10]])
        self.reject([[0,0],[10,0],[10,10],[0,10],[0,0]])

    def test_second_intersection_at_joint(self):
        self.reject([[0,0],[10,0],[2,4,4,-2],[0,4]])
        self.reject([[0,0],[10,0,5,5],[6,4,10,4],[6,7],[0,7]])
        # A hairline crossing on the returning lower edge near the joint.
        self.reject([[0,0],[10,0],[10,10,4.999999,5],[0,10]])
        describe([[0,0],[10,0],[10,10,5.000001,5],[0,10]])

    def test_hole_failures(self):
        for holes in ([[1,1,1]], [[5,5,1],[7,5,1]], [[3,3,2],[3,3,.5]],
                      [[1,1,0]], [[1,1,True]], [[1,1]], [[5,5,float("nan")]],
                      [[2,2,1]]*129):
            self.reject(BOX, holes)

    def test_bad_coordinates(self):
        for bad in ([], None, "abc", BOX*40, [[0,0,1,1], *BOX[1:]],
                    [[0,0],[3,0,1,0],[2,2]], [[False,0], *BOX[1:]],
                    [[float("inf"),0], *BOX[1:]], [[0,0],[10,0,.0002,.0002],[0,10]]):
            self.reject(bad)
