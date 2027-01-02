# SPDX-License-Identifier: LicenseRef-NXAK-Personal-1.1
"""Offline analytical geometry tests, not NX or saved-sheet evidence."""
from copy import deepcopy
import math
from unittest import TestCase
from unittest.mock import patch

import background_shapes
import revolve_sheet776 as revolve
import surface776 as surface


def cylinder(**overrides):
    spec = dict(origin=[0, 0, 0], axis=[0, 0, 1], radial=[1, 0, 0],
                angle_deg=90, poles=[[8, 0], [8, 10]])
    spec.update(overrides)
    return spec


class RevolvedSheet(TestCase):
    def test_quarter_cylinder_is_a_surface_patch(self):
        spec = cylinder()
        saved = deepcopy(spec)
        result = revolve.plan(spec)
        self.assertEqual(spec, saved)
        self.assertFalse(result["submitted"] or result["execution_verified"] or result["model_modified"])
        self.assertLess(result["conversion_check"]["max_error_mm"], 1e-10)
        request = result["submit_arguments"]
        self.assertEqual(request["shape"], "surface_patch")
        self.assertIsNone(background_shapes.recipe(request)[2])
        net = request["params"]
        self.assertAlmostEqual(net["weights"][0][1], math.sqrt(.5))
        self.assertAlmostEqual(net["poles"][0][1][1], 8)
        for u in [0, .02, .27, .55, .76, 1]:
            x, y, z = surface.point(net, u, .33)
            self.assertAlmostEqual(x*x+y*y, 64.)
            self.assertAlmostEqual(z, 3.3)

    def test_signed_turn_about_oblique_axis(self):
        net = revolve.patch(cylinder(origin=[1, 2, 3], axis=[3, 4, 0], radial=[0, 0, 9],
                                    angle_deg=-270, poles=[[5, 0], [10, 10]]))
        self.assertEqual(net["knots_u"], [0]*3+[1/3]*2+[2/3]*2+[1]*3)
        for u, expected in [(0, [7, 10, 13]), (1/3, [-1, 16, 3]), (1, [15, 4, 3])]:
            for x, y in zip(surface.point(net, u, 1), expected):
                self.assertAlmostEqual(x, y)

    def test_rational_toroidal_sector(self):
        spec = cylinder(angle_deg=328, degree=2, weights=[1, math.sqrt(.5), 1],
                        poles=[[25, 0], [25, 5], [20, 5]])
        result = revolve.plan(spec)
        self.assertEqual(result["arc_spans"], 4)
        net = result["submit_arguments"]["params"]
        for u in [0, .2, .25, .47, .62, .9, 1]:
            for v in [0, .15, .25, .5, .7, 1]:
                x, y, z = surface.point(net, u, v)
                self.assertAlmostEqual((math.hypot(x, y)-20)**2+z*z, 25.)

    def test_nonuniform_repeated_knots_and_weight_scale(self):
        spec = cylinder(angle_deg=144, degree=2, knots=[0]*3+[.25, .25]+[1]*3,
                        poles=[[4, 1], [6, 2], [7, 4], [9, 4], [11, 6]],
                        weights=[.01, .035, .02, .03, .04])
        net = revolve.patch(spec)
        self.assertEqual(net["knots_v"], spec["knots"])
        self.assertGreaterEqual(min(map(min, net["weights"])), .01)
        for x, y in zip(surface.point(net, 0, .25), [7, 0, 4]):
            self.assertAlmostEqual(x, y)

    def test_bad_frames_degenerate_or_unrepresentable_open_sheet(self):
        for change in [dict(axis=[0]*3), dict(radial=[0, 0, 1]), dict(unknown=True),
                       dict(poles=[[0, 0], [1, 3]]), dict(poles=[[1, 0], [1, 0]]),
                       dict(poles=[[1, 1]]*13), dict(poles=[[2, 1], [3, 0], [2, 1]]),
                       dict(poles=[[1, True], [1, 4]]), dict(poles=[[1, 0], [1, 2, 2]]),
                       dict(origin=[10000, 0, 0]), dict(weights=[-1, 2]), dict(weights=[1]),
                       dict(weights=[.01, 100]), dict(knots=[0, .1, 1, 1]), dict(degree=2),
                       dict(angle_deg=True), dict(angle_deg=0), dict(angle_deg=-360),
                       dict(angle_deg=359.999999), dict(angle_deg=float("nan"))]:
            with self.subTest(change=change), self.assertRaises(ValueError):
                revolve.plan(cylinder(**change))

    def test_lower_bound_weight_at_small_angles(self):
        for angle in (.2, 1, 23, -63, -254, 295):
            net = revolve.patch(cylinder(angle_deg=angle, weights=[.01, .01]))
            x, y, z = surface.point(net, .31, .4)
            self.assertAlmostEqual(math.hypot(x, y), 8.)
            self.assertAlmostEqual(z, 4.)

    def test_conversion_disagreement_blocks_plan(self):
        with patch.object(surface, "_evaluate", return_value=[-3, 4, 5]):
            with self.assertRaisesRegex(ValueError, "differs"):
                revolve.plan(cylinder())
