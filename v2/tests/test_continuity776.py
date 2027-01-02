# SPDX-License-Identifier: LicenseRef-NXAK-Personal-1.1
"""Analytic surface seam cases. No NX or Siemens content."""
import math
from unittest import TestCase

import continuity776 as seam


def strip(x0, x1, z=(0, 0, 0), offset=0):
    return dict(poles=[[[x, y+(x-x0)*offset, h] for x, h in zip((x0, (x0+x1)/2, x1), z)]
                       for y in (0, 2)])


def quarter(second=False):
    xy = [(0, 1), (-1, 1), (-1, 0)] if second else [(1, 0), (1, 1), (0, 1)]
    return dict(poles=[[[x, y, z] for x, y in xy] for z in [0, 7]],
                weights=[[1, math.sqrt(.5), 1] for _ in range(2)])


class ContinuityTests(TestCase):
    def test_rational_derivatives(self):
        jet = seam.derivatives(quarter(), 0, .5)
        self.assertEqual(jet["point"], [1., 0., 3.5])
        self.assertAlmostEqual(jet["du"][1], math.sqrt(2))
        self.assertAlmostEqual(jet["duu"][0], -2.)
        self.assertAlmostEqual(jet["duv"][2], 0.)
        report = seam.check(quarter(), "u1", quarter(True), "u0")
        self.assertTrue(report["g2"])
        self.assertLess(report["peak"]["curvature_per_mm"], 1.e-12)

    def test_spatial_gap(self):
        result = seam.check(strip(-1, 0), "u1", strip(.002, 1), "u0")
        self.assertFalse(result["g0"] or result["g1"] or result["g2"])
        self.assertAlmostEqual(result["peak"]["gap_mm"], .002)
        self.assertTrue(result["sampled_only"])

    def test_sharp_and_folded(self):
        a = strip(-1, 0)
        r = seam.check(a, "u1", strip(0, 1, (0, .5, 1)), "u0")
        self.assertTrue(r["g0"])
        self.assertFalse(r["g1"])
        self.assertAlmostEqual(r["peak"]["normal_deg"], 45.)
        fold = seam.check(a, "u1", a, "u1")
        self.assertFalse(fold["g1"])

    def test_curvature_jump(self):
        r = seam.check(strip(-1, 0), "u1", strip(0, 1, (0, 0, 1)), "u0")
        self.assertTrue(r["g1"])
        self.assertFalse(r["g2"])
        self.assertAlmostEqual(r["peak"]["curvature_per_mm"], 2.)
        self.assertAlmostEqual(seam._curvature([0., -2., 0.], [0., 1., 0.]), 3.)

    def test_reparameterized_quadratic(self):
        # Both surfaces z=x^2, different transverse speeds and tangential shear.
        a, b = strip(-1, 0, (1, 0, 0)), strip(0, 3, (0, 0, 9), offset=.7)
        b["poles"] = [list(c)[::-1] for c in zip(*b["poles"])]
        self.assertFalse(seam.check(a, "u1", b, "v0")["g0"])
        self.assertTrue(seam.check(a, "u1", b, "v0", reverse=True)["g2"])

    def test_two_sided_limits(self):
        def crease(a, b):
            return dict(degree_v=1, poles=[[[a, y, z], [b, y, z]] for y, z in [(0, 0), (1, 0), (2, 1)]])
        a, b = crease(-1, 0), crease(0, 1)
        self.assertEqual(seam.derivatives(a, 1, .5, left_v=True)["dv"][2], 0.)
        self.assertEqual(seam.derivatives(a, 1, .5)["dv"][2], 2.)
        r = seam.check(a, "u1", b, "u0")
        self.assertTrue(r["g0"])
        self.assertFalse(r["g1"])
        self.assertEqual(r["spans"], 2)
        self.assertEqual(r["worst"]["normal_deg"]["source"], "a_knot")

    def test_singular_frame(self):
        a = dict(poles=[[[0, -1, 0], [0, 0, 0]], [[0, 1, 0], [0, 2, 0]]])
        r = seam.check(a, "u1", strip(0, 1), "u0")
        self.assertTrue(r["g0"])
        self.assertIsNone(r["g1"])
        self.assertIsNone(r["g2"])
        self.assertEqual(len(r["singular_samples"]), r["samples"])

    def test_invalid_options(self):
        for kwargs in ({"reverse": 1}, {"samples_per_span": 0}, {"gap_mm": -1},
                       {"angle_deg": float("nan")}, {"curvature_per_mm": float("inf")}):
            with self.assertRaises(ValueError):
                seam.check(strip(-1, 0), "u1", strip(0, 1), "u0", **kwargs)
        with self.assertRaises(ValueError):
            seam.check(strip(-1, 0), "u1", strip(0, 1), "u2")
