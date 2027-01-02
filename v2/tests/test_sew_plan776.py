# SPDX-License-Identifier: LicenseRef-NXAK-Personal-1.1
"""Offline shell checks. The box is an acceptance input, not NX evidence."""
from copy import deepcopy
from fractions import Fraction
import math
from unittest import TestCase

import sew_plan776 as sew
import surface776 as surface


def box(length=20, width=12, height=5):
    """Six outward bilinear faces. U across columns, V down rows."""
    a, b, c = [0, 0, 0], [length, 0, 0], [length, width, 0]
    d = [0, width, 0]
    e, f, g, h = [[x, y, height] for x, y, z in (a, b, c, d)]
    sheets = [dict(poles=deepcopy([[p, q], [s, r]]))
              for p, q, r, s in ((a, d, c, b), (e, f, g, h), (a, b, f, e),
                                  (b, c, g, f), (c, d, h, g), (d, a, e, h))]
    return dict(sheets=sheets, tolerance_mm=.001, expected_mm3=length*width*height)


def curved_box():
    """Six sheets, quadratic top. Exact added volume = 240 * 3 * (1/3)**2."""
    spec = box(20, 12, 5)
    spec["sheets"][1] = dict(poles=[[[x, y, 8 if (x, y) == (10, 6) else 5]
                                     for x in (0, 10, 20)] for y in (0, 6, 12)])
    spec["expected_mm3"] = 1280
    return spec


def translated(spec, offset):
    copy = deepcopy(spec)
    for sheet in copy["sheets"]:
        for row in sheet["poles"]:
            for p in row:
                p[:] = [x+y for x, y in zip(p, offset)]
    return copy


class SewPreflight(TestCase):
    def test_oriented_box_and_idempotence(self):
        s = box()
        saved = deepcopy(s)
        result = sew.validate(s)
        self.assertEqual(result, sew.validate(result))
        self.assertEqual(s, saved)
        self.assertEqual(set(result), {"sheets", "tolerance_mm", "expected_mm3"})
        for selection in ((1,), (2, 3), (1, 2, 3, 4, 5)):
            p = box()
            for i in selection:
                for row in p["sheets"][i]["poles"]:
                    row.reverse()
            self.assertEqual(sew.validate(p), result)
        inward = box()
        inward["sheets"][0]["poles"].reverse()
        once = sew.validate(inward)
        self.assertEqual(sew.validate(once), once)

    def test_curved_cover_sections_and_integral(self):
        result = sew.validate(curved_box())
        self.assertEqual(result, sew.validate(result))
        top = result["sheets"][1]
        self.assertEqual(top["poles"][1][1], [10, 6, 8])
        # z(x,y) = 5 + 12 u(1-u) v(1-v), u=x/20, v=y/12.
        # Independently integrate each quadratic factor over its unit interval.
        factor = Fraction(1, 2)-Fraction(1, 3)
        volume = 20*12*(5+12*factor**2)
        self.assertEqual(volume, result["expected_mm3"])
        # 2 x 2 Gauss quadrature is exact for this biquadratic graph.
        stations = [(1+s/math.sqrt(3))/2 for s in (-1, 1)]
        sampled = 20*12*sum(surface.point(top, u, v)[2] for u in stations for v in stations)/4
        self.assertAlmostEqual(sampled, float(volume))
        # Three YZ sections. Their midline heights are not pole heights.
        for x, mid in ((4, 5.48), (5, 5.5625), (10, 5.75)):
            for y in (0, 3, 6, 9, 12):
                actual = surface.point(top, x/20, y/12)
                height = 5+(mid-5)*y*(12-y)/36
                for value, expected in zip(actual, (x, y, height)):
                    self.assertAlmostEqual(value, expected)

    def test_nonuniform_knots_and_degree_refinement(self):
        s = box()
        s["sheets"][1] = dict(poles=[[[x, y, 5] for x in (0, 6, 20)] for y in (0, 12)],
                              degree_u=1, knots_u=[0, 0, .3, 1, 1])
        s["sheets"][2] = dict(poles=[[[x, 0, z] for x in (0, 10, 20)] for z in (0, 5)],
                              weights=[[3]*3]*2)
        for row in s["sheets"][1]["poles"]:
            row.reverse()
        s["sheets"][1]["knots_u"][2] = .7
        out = sew.validate(s)
        self.assertEqual(out, sew.validate(out))
        self.assertEqual(out["sheets"][1]["knots_u"], [0, 0, .3, 1, 1])

    def test_unequal_interior_with_matching_corners(self):
        s = box()
        s["sheets"][1]["poles"] = [[[0, y, 5], [10, y, 6], [20, y, 5]] for y in (0, 12)]
        with self.assertRaisesRegex(ValueError, "full edge"):
            sew.validate(s)
        s["sheets"][1]["poles"] = [[[x, y, 5] for x in (0, 10, 20)] for y in (0, 12)]
        s["sheets"][1]["weights"] = [[1, .7, 1]]*2
        with self.assertRaisesRegex(ValueError, "full edge"):
            sew.validate(s)

    def test_disconnected_pinched_non_manifold_or_open(self):
        for shift in ([40, 0, 0], [20, 12, 5], [20, 0, 0]):
            s = box()
            s["sheets"].extend(translated(box(), shift)["sheets"])
            with self.subTest(offset=shift), self.assertRaises(ValueError):
                sew.validate(s)
        s = box()
        s["sheets"].pop()
        with self.assertRaisesRegex(ValueError, "mate"):
            sew.validate(s)
        s = box()
        s["sheets"].append(s["sheets"][1])
        with self.assertRaisesRegex(ValueError, "mate"):
            sew.validate(s)
        with self.assertRaisesRegex(ValueError, "orientable"):
            sew._walk({0: [(1, True), (2, True)], 1: [(2, True)], 2: []})

    def test_tolerance_and_no_automatic_widening(self):
        s = box()
        s["sheets"][1]["poles"][0][0][2] += .0002
        self.assertEqual(sew.validate(s)["tolerance_mm"], .001)
        with self.assertRaises(ValueError):
            sew.validate(dict(s, tolerance_mm=.0001))
        groups = [[[0, 0, 0], [.0008, 0, 0]]]
        with self.assertRaisesRegex(ValueError, "ambiguous"):
            sew._vertex(groups, [.0016, 0, 0], .001)

    def test_reject_bad_inputs(self):
        for change in (dict(expected_mm3=True), dict(expected_mm3=0), dict(tolerance_mm=.1),
                       dict(tolerance_mm=float("nan")), dict(sheets=[]), dict(sheets=[{}]*13),
                       dict(sheets=box()["sheets"][:3]), dict(path="x")):
            with self.subTest(change=change), self.assertRaises(ValueError):
                sew.validate(dict(box(), **change))
        with self.assertRaises(ValueError):
            sew.validate(box(height=.001))

    def test_degenerate_collapsed_net(self):
        s = box()
        for sheet in s["sheets"]:
            for row in sheet["poles"]:
                for p in row:
                    x, y, z = p
                    p[:] = [x+z, y+z, 0]
        with self.assertRaisesRegex(ValueError, "collapsed sampled"):
            sew.validate(s)
