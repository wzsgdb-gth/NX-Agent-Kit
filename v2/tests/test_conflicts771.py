import ast
from pathlib import Path
import unittest

import conflicts771 as checks


def box(mode="add", low=0, high=10, width=10, axis="Z"):
    w = width
    return ("Box", mode, "poly", axis, low, high,
            [[-w,-w], [w,-w], [w,w], [-w,w]])


def drill(radius=3, low=0, high=10, x=0, y=0, mode="cut", axis="Z"):
    return ("Round", mode, "cyl", axis, low, high, x, y, radius)


class VolumeConflicts(unittest.TestCase):
    def test_embedded(self):
        ast.parse(Path(checks.__file__).read_bytes(), feature_version=(3, 7))

    def test_smaller_offset_hole_inside_bore(self):
        with self.assertRaisesRegex(ValueError, r"expanded step 3 .*expanded step 2"):
            checks.check_conflicts([box(), drill(5), drill(2, -1, 12, x=2)])

    def test_depth_and_radius_steps_are_useful(self):
        checks.check_conflicts([box(), drill(6, 7), drill(3), drill(4, 4)])
        checks.check_conflicts([box(), drill(4), drill(2, x=2.001)])

    def test_rectangular_pocket_and_circular_cut(self):
        pocket = box("cut", 4, 12, 5)
        with self.assertRaisesRegex(ValueError, "previously removed"):
            checks.check_conflicts([box(), pocket, drill(4, 4, 11)])
        checks.check_conflicts([box(), pocket, drill(4, 3, 11)])

    def test_box_fits_in_cylinder_only_when_corners_fit(self):
        with self.assertRaisesRegex(ValueError, "existing solid"):
            checks.check_conflicts([drill(6, mode="add"), box(width=4)])
        checks.check_conflicts([drill(5, mode="add"), box(width=4)])

    def test_perpendicular_containment_on_all_axes(self):
        for axis in "XYZ":
            with self.subTest(axis=axis):
                with self.assertRaisesRegex(ValueError, "existing solid"):
                    checks.check_conflicts([box(low=-5, axis=axis),
                                            drill(2, 0, 3, mode="add", axis="Y")])

    def test_cuts_allow_refill_and_vice_versa(self):
        checks.check_conflicts([box(), drill(4), drill(4, mode="add"), drill(2)])
        checks.check_conflicts([box(), drill(3), box(width=2)])

    def test_unrelated_addition_does_not_erase_known_void(self):
        with self.assertRaisesRegex(ValueError, "expanded step 4 .*expanded step 2"):
            checks.check_conflicts([box(), drill(4), drill(1, 9, 12, x=8, mode="add"), drill(2)])

    def test_unknown_outer_profile_cannot_prove_containment(self):
        for outline in ([(0,0), (8,0), (0,8)], [(0,0), (8,0), (8,8), (0,8,1,6)]):
            checks.check_conflicts([("Base","add","poly","Z",0,10,outline),
                                    drill(1, x=6, y=6, mode="add")])

    def test_unrelated_arc_may_overlap_a_prior_cut(self):
        arc = ("Boss", "add", "poly", "Z", 8, 12, [(5,5), (8,5), (8,8,0,0)])
        checks.check_conflicts([box(), drill(4), arc, drill(2)])
