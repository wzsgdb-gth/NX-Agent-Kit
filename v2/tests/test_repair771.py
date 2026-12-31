"""Conservative equivalent construction for a previously reviewed drawing."""
import ast
from copy import deepcopy
from pathlib import Path
import unittest

import feature_plan
import repair771 as repair


class NXException(Exception):
    pass


STOCK = ("base", "add", "poly", "Z", 0, 10, [(0, 0), (10, 0), (10, 8), (0, 8)])
HOLE = ("drill", "cut", "cyl", "Z", 0, 10, 4, 4, 2)
ERROR = NXException("Boolean operation failed")


class EquivalentRetry(unittest.TestCase):
    def test_embedded_syntax(self):
        ast.parse(Path(repair.__file__).read_bytes(), feature_version=(3, 7))

    def test_extension_matches_both_ends_or_only_one(self):
        for lo, hi, expected in [(0, 10, (-.25, 10.25)), (-1, 10, (-1, 10.25)),
                                 (0, 11, (-.25, 11))]:
            op = (*HOLE[:4], lo, hi, *HOLE[6:])
            rows = [STOCK, op]
            before = deepcopy(rows)
            out = repair.diagnose(rows, 2, NXException("  BOOLEAN  OPERATION Failed. "), "boolean")
            self.assertEqual(out["strategy"], "extend_through")
            self.assertEqual(out["candidate"], (*op[:4], *expected, *op[6:]))
            feature_plan.validate([STOCK, out["candidate"]])
            self.assertEqual(before, rows)

    def test_short_or_already_clear_cut_not_retried(self):
        for lo, hi in [(0, 9.99999999), (.00000001, 11), (1, 8), (-1, 11)]:
            op = (*HOLE[:4], lo, hi, *HOLE[6:])
            self.assertIsNone(repair.diagnose([STOCK, op], 2, ERROR, "boolean")["candidate"])

    def test_out_of_bounds_not_extended(self):
        for lo, hi in [(-10000, 0), (0, 10000)]:
            steps = [(*s[:4], lo, hi, *s[6:]) for s in [STOCK, HOLE]]
            self.assertEqual(repair.diagnose(steps, 2, ERROR, "boolean")["reason"],
                             "overtravel_out_of_bounds")

    def test_prior_off_axis_material(self):
        extra = ("other", "add", "cyl", "Y", 0, 5, 2, 9, 2)
        self.assertEqual(repair.diagnose([STOCK, extra, HOLE], 3, ERROR, "boolean")["reason"],
                         "through_cut_unproven")
        # Future material has not been built, so it does not affect this step.
        self.assertEqual(repair.diagnose([STOCK, HOLE, extra], 2, ERROR, "boolean")["strategy"],
                         "extend_through")
        for pts in [[(1, 1), (4, 1), (4, 11)], [(1, 1), (4, 1, 2, 0), (4, 4)]]:
            step = ("other", "add", "poly", "X", 0, 2, pts)
            self.assertIsNone(repair.diagnose([STOCK, step, HOLE], 3, ERROR, "boolean")["candidate"])

    def test_profile_arc_keeps_original_through_point(self):
        step = (*STOCK[:6], [(0, 0), (8, 0, 4, -3), (8, 8), (0, 8, 4, 11)])
        err = NXException("截面无效。")
        out = repair.diagnose([step], 1, err, "create")
        self.assertEqual(out["strategy"], "reverse_profile")
        rev = out["candidate"]
        self.assertEqual(rev[:6], step[:6])
        self.assertEqual(rev[6], [(0, 8), (8, 8, 4, 11), (8, 0), (0, 0, 4, -3)])
        feature_plan.validate([rev])
        self.assertEqual(repair.diagnose([rev], 1, err, "create")["candidate"], step)

    def test_reject_guessing_and_non_geometry_errors(self):
        for i, error, phase in [
            (0, ERROR, "boolean"), (True, ERROR, "boolean"), (3, ERROR, "boolean"),
            (1, ERROR, "boolean"), (2, ERROR, "create"), (2, ERROR, "verify"),
            (2, RuntimeError(str(ERROR)), "boolean"), (2, NXException("Invalid section"), "create"),
            (2, NXException("Boolean operation failed: license"), "boolean"),
        ]:
            result = repair.diagnose([STOCK, HOLE], i, error, phase)
            self.assertIsNone(result["candidate"])
            self.assertEqual(result["strategy"], "none")
            self.assertNotIn("license", str(result))
