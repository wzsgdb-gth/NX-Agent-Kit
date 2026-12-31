"""Offline checks for dimensioned hole groups. No NX calls."""
import ast
from copy import deepcopy
from pathlib import Path
from unittest import TestCase

import holes771
import operations771


DIMS = {"D": 8, "P": 12, "T": 0.01}
BASE = dict(stage="Pad", mode="add", axis="Z", start=0, end=10,
            shape="box", rect=[-30, -30, 30, 30])
CUT = dict(stage="Holes", mode="cut", axis="Z", start=-1, end=11,
           shape="cyl", center=[0, 0], radius=["div", "$D", 2])
GROUP = dict(name="pair", axis="Z", indices=[2, 3], centers=[[0, 0], ["$P", 0]],
             diameter="$D", tolerance_mm="$T")


def plan(*cuts):
    return operations771.compile_steps([BASE] + list(cuts), DIMS)


def check(steps, *groups):
    return holes771.check_holes(list(groups), DIMS, steps)


class HoleChecks(TestCase):
    def setUp(self):
        self.pair = plan(dict(CUT, repeat={"count": 2, "delta": ["$P", 0, 0]}))

    def test_compatibility_and_legacy(self):
        ast.parse(Path(holes771.__file__).read_bytes(), feature_version=(3, 7))
        self.assertEqual(check(self.pair), 0)
        before = deepcopy((self.pair, GROUP))
        self.assertEqual(check(self.pair, GROUP), 2)
        self.assertEqual((self.pair, GROUP), before)

    def test_pattern_and_order(self):
        steps = plan(dict(CUT, center=["$P", 0], repeat={"count":4, "center":[0,0]}))
        group = dict(GROUP, indices=[2,3,4,5], tolerance_mm=0,
                     centers=[[12,0],[0,12],[-12,0],[0,-12]])
        self.assertEqual(check(steps, group), 4)
        with self.assertRaisesRegex(ValueError, "expanded step 5.*center"):
            check(steps, dict(group, indices=[2,5,4,3]))

    def test_mirror_local_coordinates(self):
        for axis in ("X", "Y", "Z"):
            plane = "Y" if axis == "X" else "X"
            steps = plan(dict(CUT, axis=axis, center=[6, 4], mirror={"axis":plane, "at":0}))
            self.assertEqual(check(steps, dict(GROUP, axis=axis, centers=[[6,4],[-6,4]])), 2)

    def test_position_tolerance_is_radial(self):
        for delta in (0.006, 0.008):
            group = dict(GROUP, centers=[[0.008, delta], [12,0]])
            if delta == 0.006:
                self.assertEqual(check(self.pair, group), 2)
            else:
                with self.assertRaisesRegex(ValueError, "step 2.*deviation"):
                    check(self.pair, group)

    def test_diameter_and_axis(self):
        self.assertEqual(check(self.pair, dict(GROUP, diameter=8.01)), 2)
        with self.assertRaisesRegex(ValueError, "step 2.*diameter"):
            check(self.pair, dict(GROUP, diameter=8.011))
        for attrs in (dict(axis="Y"), dict(indices=[1, 3])):
            with self.assertRaisesRegex(ValueError, "expected cylindrical cut"):
                check(self.pair, dict(GROUP, **attrs))

    def test_min_web(self):
        self.assertEqual(check(self.pair, dict(GROUP, min_web_mm=["sub", "$P", "$D"])), 2)
        with self.assertRaisesRegex(ValueError, "step 3.*step 2.*insufficient web"):
            check(self.pair, dict(GROUP, min_web_mm=4.001))

    def test_overlapping_depth_only(self):
        pair = dict(GROUP, centers=[[0,0],[0,0]])
        self.assertEqual(check(plan(dict(CUT,end=5),dict(CUT,start=5)), pair), 2)
        for offset in (0, 7.99):
            steps = plan(dict(CUT,end=5),dict(CUT,start=4,center=[offset,0]))
            with self.assertRaisesRegex(ValueError, "step 3.*step 2.*overlap"):
                check(steps, dict(GROUP, centers=[[0,0],[offset,0]]))

    def test_counterbore(self):
        steps = plan(CUT, dict(CUT,start=8,radius=6))
        pilot = dict(GROUP, indices=[2], centers=[[0,0]])
        seat = dict(pilot, name="seat", diameter=12, indices=[3])
        self.assertEqual(check(steps, pilot, seat), 2)
        with self.assertRaisesRegex(ValueError, "group 2.*repeated"):
            check(steps, pilot, pilot)

    def test_invalid_groups(self):
        for wrong in (False, {}, None, [GROUP]*201):
            with self.assertRaises(ValueError):
                holes771.check_holes(wrong, DIMS, self.pair)
        for attrs in (dict(name=" "), dict(axis="XY"), dict(diameter=0), dict(extra=1),
                      dict(indices=[2,2]), dict(indices=[0,3]), dict(indices=[2,False]),
                      dict(indices=[2,4]), dict(centers=[]), dict(centers=[[0,0],["$missing",0]]),
                      dict(tolerance_mm=-1), dict(min_web_mm=float("nan")), dict(diameter=True)):
            with self.assertRaises(ValueError):
                check(self.pair, dict(GROUP, **attrs))
