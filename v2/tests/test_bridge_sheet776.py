# SPDX-License-Identifier: LicenseRef-NXAK-Personal-1.1
"""Offline two-sided Bezier bridge checks, without NX."""
from copy import deepcopy
from itertools import product
import math
from unittest import TestCase
from unittest.mock import patch

import background_shapes
import bridge_sheet776 as bridge
import continuity776 as seam
import surface776 as surface


def sample():
    return dict(a=dict(poles=[[[0, 0, 0], [10, 0, 0]], [[0, 8, 0], [10, 8, 0]]]), edge_a="u1",
                b=dict(poles=[[[20, 0, 2], [30, 0, 2]], [[20, 8, 2], [30, 8, 2]]]), edge_b="u0")


def orient(rows, edge, source, reverse):
    if reverse:
        rows = rows[::-1]
    if edge[1] != source[1]:
        rows = [row[::-1] for row in rows]
    if edge[0] != source[0]:
        rows = [list(row) for row in zip(*rows)]
    return rows


class BridgeTests(TestCase):
    def test_two_grades(self):
        for grade, n in (("g1", 3), ("g2", 5)):
            spec = dict(sample(), continuity=grade)
            saved = deepcopy(spec)
            r = bridge.plan(spec)
            self.assertEqual(saved, spec)
            self.assertFalse(r["execution_verified"] or r["submitted"] or r["model_modified"])
            self.assertTrue(r["sampled_only"])
            self.assertTrue(all(x[grade] for x in r["seams"].values()))
            self.assertEqual(r["seams"]["a"]["g2"], grade == "g2")
            req = r["submit_arguments"]
            self.assertEqual(req["shape"], "surface_patch")
            self.assertIsNone(background_shapes.recipe(req)[2])
            self.assertEqual(req["params"]["degree_u"], n)
            for x, y in zip(surface.point(req["params"], .5, .5), [15, 4, 1]):
                self.assertAlmostEqual(x, y)

    def test_all_boundary_orientations(self):
        edges = ("u0", "u1", "v0", "v1")
        for ea, eb, rev in product(edges, edges, (False, True)):
            p = sample()
            p["a"]["poles"] = orient(p["a"]["poles"], ea, "u1", False)
            p["b"]["poles"] = orient(p["b"]["poles"], eb, "u0", rev)
            with self.subTest(ea=ea, eb=eb, reverse=rev):
                net = bridge.patch(dict(p, edge_a=ea, edge_b=eb, reverse=rev, continuity="g2"))
                for v in (.15, .7):
                    self.assertAlmostEqual(surface.point(net, .33, v)[1], 8*v)

    def test_degree_elevation_curved_boundaries_and_weights(self):
        p = sample()
        p["a"] = dict(poles=[[[0, y, 1], [5, y, 0], [10, y, 0]] for y in (0, 8)],
                      weights=[[1, .95, 1], [1, .98, 1]])
        p["b"] = dict(poles=[[[20, y, z], [25, y, z], [30, y, z+1]]
                             for y, z in ((0, 2), (4, 3), (8, 2))],
                      weights=[[1, 1, 1], [.85, .85, .85], [1, 1, 1]])
        net = bridge.patch(dict(p, continuity="g2", scale_a=.8, scale_b=.9))
        self.assertEqual(net["degree_v"], 2)
        for side, target in (("u0", "a"), ("u1", "b")):
            report = seam.check(net, side, p[target], p["edge_"+target], samples_per_span=31)
            self.assertLess(report["peak"]["curvature_per_mm"], 1.e-10)
            self.assertTrue(report["g2"])

    def test_rational_quarter_cylinder(self):
        def arc(x):
            return dict(poles=[[[a, 6, 0], [a, 6, 6], [a, 0, 6]] for a in (x, x+10)],
                        weights=[[1, math.sqrt(.5), 1]]*2)
        net = bridge.patch(dict(a=arc(0), b=arc(20), edge_a="v1", edge_b="v0", continuity="g2"))
        for u, v in ((.1, .45), (.75, .7), (.38, .125)):
            x, y, z = surface.point(net, u, v)
            self.assertAlmostEqual(x, 10+10*u)
            self.assertAlmostEqual(y*y+z*z, 36)

    def test_bad_orientation_or_unsupported(self):
        p = sample()
        for changes in (dict(reverse=True), dict(edge_a="u0"), dict(edge_b="u1"), dict(edge_a="x0"),
                        dict(reverse=1), dict(scale_a=0), dict(scale_b=float("nan")),
                        dict(continuity="g3"), dict(tolerance=100), dict(b=p["a"], edge_b="u1"),
                        dict(a=dict(poles=[[[0,y,0],[5,y,0],[10,y,0]] for y in (0,8)], degree_u=1)),
                        dict(a=dict(poles=[[[9,y,0],[10,y,0]] for y in (0,8)], weights=[[100,.01]]*2))):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                bridge.plan(dict(p, **changes))

    def test_reject_failed_or_indeterminate_second_join(self):
        original = seam.check
        for result in (False, None):
            def check(*args, **kwargs):
                report = original(*args, **kwargs)
                if args[1] == "u1":
                    report["g2"] = result
                return report
            with patch.object(seam, "check", side_effect=check), self.assertRaisesRegex(ValueError, "seam b"):
                bridge.plan(dict(sample(), continuity="g2"))
