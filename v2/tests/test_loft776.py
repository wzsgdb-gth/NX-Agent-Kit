# SPDX-License-Identifier: LicenseRef-NXAK-Personal-1.1
"""Analytic and synthetic checks for piecewise ruled section lofts."""
import math
from types import SimpleNamespace as NS
from unittest import TestCase

import loft776 as loft


def rectangle(at, w, h):
    return dict(at=at, vertices=[[0, 0], [w, 0], [w, h], [0, h]])


def circle(at, r, x=0):
    return dict(at=at, radius=r, center=[x, 0])


class TestLoft(TestCase):
    def test_circle_spans(self):
        for axis in "XYZ":
            p = dict(axis=axis, sections=[circle(-4, 8), circle(2, 5, 3), circle(14, 5)])
            self.assertAlmostEqual(loft.volume(p), math.pi*(2*(64+40+25)+12*25))

    def test_integrate_width_height(self):
        # Linear widths 4+t and heights 6+2t over [0,1], scaled up by 12.
        p = dict(axis="Z", sections=[rectangle(0, 4, 6), rectangle(12, 5, 8)])
        self.assertAlmostEqual(loft.volume(p), 12*(24+7+2/3))

    def test_interior_collapse_not_at_midpoint(self):
        # A rotation by two vertex indices makes edges vanish at t=1/3.
        a, b = rectangle(0, 2, 3), rectangle(1, 4, 6)
        b["vertices"] = [[0, 0], [-4, 0], [-4, -6], [0, -6]]
        with self.assertRaises(ValueError):
            loft.volume(dict(axis="X", sections=[a, b]))

    def test_invalid_polygons(self):
        for pts in ([[0, 0], [0, 2], [2, 2], [2, 0]],
                    [[0, 0], [3, 0], [3, 2], [0, 0]],
                    [[0, 0], [1, 2], [3, 2], [1, 3]],
                    [[0, 0], [2, 2], [0, 2], [2, 0]],
                    [[0, 0], [2, 0], [1, 2]]):
            with self.subTest(points=pts), self.assertRaises(ValueError):
                loft.validate(dict(axis="Z", sections=[rectangle(0, 4, 3), dict(at=2, vertices=pts)]))

    def test_manifest_rejection(self):
        for sections in ([circle(0, 2)], [circle(1, 2), circle(1, 3)],
                         [circle(0, 2), rectangle(1, 2, 2)], [circle(0, 1), circle(2, True)],
                         [circle(0, 1), circle(2, float("nan"))],
                         [circle(0, 1), dict(circle(2, 1), script="file")],
                         [circle(i, 1) for i in range(17)]):
            with self.assertRaises(ValueError):
                loft.validate(dict(axis="X", sections=sections))

    def test_wall_probes(self):
        p = dict(axis="Y", sections=[circle(-1, 1), circle(1, 3, 2)])
        m = NS(AskPointContainment=lambda pt, tag: 1 if math.hypot(pt[0]-1, pt[2]) < 2 else 2)
        self.assertEqual(loft._probe_boundaries(NS(Modeling=m), NS(Tag=8), p), 8)
        m.AskPointContainment = lambda *args: 1
        with self.assertRaises(ValueError):
            loft._probe_boundaries(NS(Modeling=m), NS(Tag=8), p)
