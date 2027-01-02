# SPDX-License-Identifier: LicenseRef-NXAK-Personal-1.1
"""Analytical Coons conversion checks without NX."""
from copy import deepcopy
import math
from unittest import TestCase
from unittest.mock import patch

import background_shapes
import coons_sheet776 as coons
import surface776 as surface


def sample():
    return dict(u0=[[0, 0, 0], [0, 30, 0]],
                u1=[[40, 0, 0], [40, 15, 4], [40, 30, 0]],
                v0=[[0, 0, 0], [20, 0, 5], [40, 0, 0]],
                v1=[[0, 30, 0], [40, 30, 0]])


def bernstein(points, t):
    n = len(points)-1
    return [sum(math.comb(n, i)*t**i*(1-t)**(n-i)*p[k] for i, p in enumerate(points))
            for k in range(3)]


class CoonsTests(TestCase):
    def test_independent_curved_sheet(self):
        p = sample()
        saved = deepcopy(p)
        report = coons.plan(p)
        self.assertEqual(p, saved)
        self.assertFalse(report["execution_verified"] or report["submitted"] or report["model_modified"])
        self.assertTrue(report["sampled_only"])
        self.assertEqual(report["conversion_check"]["samples"], 49)
        self.assertLess(report["conversion_check"]["max_error_mm"], 1e-10)
        request = report["submit_arguments"]
        self.assertIsNone(background_shapes.recipe(request)[2])
        self.assertEqual(request["shape"], "surface_patch")
        net = request["params"]
        self.assertEqual(net["degree_u"], 2)
        self.assertEqual(net["degree_v"], 2)
        self.assertEqual(net["poles"][1][1], [20, 15, 4.5])
        for u, v in [(.12, .41), (.77, .94), (.5, .5)]:
            x, y, z = surface.point(net, u, v)
            self.assertAlmostEqual(x, 40*u)
            self.assertAlmostEqual(y, 30*v)
            self.assertAlmostEqual(z, 10*u*(1-u)*(1-v)+8*v*(1-v)*u)

    def test_unequal_degree_preserves_each_boundary(self):
        p = sample()
        p["v1"] = [[0, 30, 0], [8, 31, 4], [16, 29, 3],
                   [24, 33, 5], [32, 29, 2], [40, 30, 0]]
        p["u0"] = [[0, 0, 0], [-2, 10, 8], [1, 20, 5], [0, 30, 0]]
        net = coons.patch(p)
        self.assertEqual((net["degree_u"], net["degree_v"]), (5, 3))
        for t in [0, .145, .4, .7, .825, 1]:
            for key, u, v in [("u0", 0, t), ("u1", 1, t), ("v0", t, 0), ("v1", t, 1)]:
                for a, b in zip(surface.point(net, u, v), bernstein(p[key], t)):
                    self.assertAlmostEqual(a, b)

    def test_bilinear_saddle(self):
        p = dict(u0=[[0, 0, 1], [0, 30, -1]], u1=[[40, 0, -1], [40, 30, 1]],
                 v0=[[0, 0, 1], [40, 0, -1]], v1=[[0, 30, -1], [40, 30, 1]])
        net = coons.patch(p)
        self.assertEqual(net["poles"], [p["v0"], p["v1"]])
        self.assertAlmostEqual(surface.point(net, .2, .7)[2], (1-2*.2)*(1-2*.7))

    def test_invalid_edges_or_corners(self):
        for key, value in (("u0", []), ("v0", [[0, 0, 0]]*7),
                           ("weights", [1]), ("v1", [[40, 30, 0], [0, 30, 0]]),
                           ("u1", [[40, 0, 0], [40, 30, .00000001]]),
                           ("v0", [[0, 0, 0], [20, math.nan, 3], [40, 0, 0]]),
                           ("v0", [[0, 0, 0], [20, True, 3], [40, 0, 0]])):
            p = sample()
            p[key] = value
            with self.subTest(key=key, value=value), self.assertRaises(ValueError):
                coons.patch(p)

    def test_singular_crossed_boundaries(self):
        p = dict(u0=[[0, 0, 0], [40, 30, 0]], u1=[[40, 0, 0], [0, 30, 0]],
                 v0=[[0, 0, 0], [40, 0, 0]], v1=[[40, 30, 0], [0, 30, 0]])
        with self.assertRaisesRegex(ValueError, "singular"):
            coons.patch(p)

    def test_sampling_detects_wrong_interior(self):
        net = coons.patch(sample())
        net["poles"][1][1][2] += .01
        with patch.object(coons, "_net", return_value=net):
            with self.assertRaisesRegex(ValueError, "differs"):
                coons.plan(sample())
