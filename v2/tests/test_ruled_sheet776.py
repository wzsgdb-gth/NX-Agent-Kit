# SPDX-License-Identifier: LicenseRef-NXAK-Personal-1.1
"""Analytical geometry and offline handoff only. No NX installation needed."""
import ast
from copy import deepcopy
import math
from pathlib import Path
from unittest import TestCase
from unittest.mock import patch

import background_shapes
import ruled_sheet776 as ruled
import surface776 as surface


def rails():
    return [dict(degree=2, poles=[[10, 0, 0], [10, 10, 0], [0, 10, 0]],
                 weights=[1, math.sqrt(.5), 1]),
            dict(degree=2, poles=[[12, 0, 15], [12, 4, 16], [5, 12, 17], [0, 12, 15]],
                 knots=[0, 0, 0, .4, 1, 1, 1])]


def line(y, end=10):
    return dict(degree=1, poles=[[0, y, 0], [end, y, 0]])


class Ruled(TestCase):
    def test_arc_and_spatial_rail_handoff(self):
        ast.parse(Path(ruled.__file__).read_bytes(), feature_version=(3, 7))
        spec = dict(curves=rails())
        original = deepcopy(spec)
        p = ruled.patch(spec)
        self.assertEqual(spec, original)
        self.assertEqual(p["knots_u"], spec["curves"][1]["knots"])
        self.assertEqual(p["degree_v"], 1)
        for i in range(31):
            u = i/30
            x, y, z = surface.point(p, u, 0)
            self.assertAlmostEqual(math.hypot(x, y), 10)
            self.assertEqual(z, 0)
        plan, _, volume = background_shapes.recipe(dict(shape="surface_patch", params=p))
        self.assertEqual(plan["op"], "surface_patch")
        self.assertIsNone(volume)

    def test_rational_parameter_is_not_linear_distance(self):
        p = ruled.patch(dict(curves=[line(0), dict(line(9), weights=[2, 2])]))
        self.assertEqual(surface.point(p, .5, .5), [5., 6., 0.])

    def test_refinement_preserves_admissible_weight_limits(self):
        a, b = rails()
        b["knots"][3] = .04
        for limit in (.01, 100.):
            a["weights"] = [limit]*3
            net = ruled.patch(dict(curves=[a, b]))
            for w in net["weights"][0]:
                self.assertAlmostEqual(w, limit)

    def test_union_and_repetition(self):
        a = dict(degree=2, poles=[[i, 0, 0] for i in range(5)], knots=[0]*3+[.3, .3]+[1]*3)
        b = dict(degree=2, poles=[[4-i, 5, i] for i in range(5)],
                 knots=[0]*3+[.2, .7]+[1]*3, weights=[1, 2, 3, 2, 1])
        p = ruled.patch(dict(curves=[a, b], reverse_second=True))
        self.assertEqual(p["knots_u"], [0]*3+[.3, .3, .8]+[1]*3)
        self.assertEqual(p["poles"][1][0], b["poles"][-1])
        self.assertEqual(len(p["poles"][0]), 6)
        self.assertEqual(surface.point(p, .3, 0), [2., 0., 0.])

    def test_opposite_orientation_has_interior_singularity(self):
        a, b = line(0), dict(line(3), poles=[[17, 3, 0], [2, 3, 0]])
        with self.assertRaisesRegex(ValueError, "singular"):
            ruled.patch(dict(curves=[a, b]))
        self.assertEqual(ruled.patch(dict(curves=[a, b], reverse_second=True))["poles"][1][0], [2, 3, 0])

    def test_collapsed_endpoints_and_contradictions(self):
        a, b = rails()
        for spec in [None, {}, dict(curves=[a]), dict(curves=[a, b], reverse_second=1),
                     dict(curves=[a, b], extra=42), dict(curves=[a, a]),
                     dict(curves=[a, line(10)]), dict(curves=[line(0), line(0, 7)]),
                     dict(curves=[a, dict(b, degree=True)]), dict(curves=[a, dict(b, knots=[0, 1])]),
                     dict(curves=[a, dict(b, weights=[1, 1, 0, 1])]),
                     dict(curves=[a, dict(b, weights=[1, float("nan"), 1, 1])]),
                     dict(curves=[a, dict(b, file="x")])]:
            with self.subTest(spec=spec), self.assertRaises(ValueError):
                ruled.patch(spec)

    def test_limit_and_spacing(self):
        def rail(y, interior):
            return dict(degree=1, poles=[[i, y, 0] for i in range(len(interior)+2)],
                        knots=[0, 0]+interior+[1, 1])
        for left, right in [([.3], [.30001]),
                            ([i/20 for i in range(1, 12, 2)], [i/20 for i in range(2, 13, 2)])]:
            with self.assertRaises(ValueError):
                ruled.patch(dict(curves=[rail(0, left), rail(5, right)]))

    def test_corrupt_refinement_is_detected(self):
        original = ruled._insert

        def wrong(*args):
            row, knots = original(*args)
            row[1][0] += .1
            return row, knots

        with patch.object(ruled, "_insert", side_effect=wrong), self.assertRaisesRegex(ValueError, "departed"):
            ruled.patch(dict(curves=rails()))
