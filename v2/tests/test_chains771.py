"""Regressions for nominal dimension chains. No NX runtime required."""
import ast
import copy
from pathlib import Path
import unittest

import chains771


def chain(name="Pitch", left="$length", right=100, tolerance=0):
    return dict(name=name, left=left, right=right, tolerance_mm=tolerance)


class DimensionChains(unittest.TestCase):
    def setUp(self):
        self.dims = dict(length=100, pitch=20, end=10, gap=-2)

    def check(self, *rows):
        return chains771.check_chains(list(rows), self.dims)

    def test_compatible_and_optional(self):
        ast.parse(Path(chains771.__file__).read_bytes(), feature_version=(3, 7))
        self.assertEqual(self.check(), 0)
        rows = [chain(str(i)) for i in range(64)]
        self.assertEqual(self.check(*rows), 64)
        for bad in [None, False, {}, (), rows + [chain("overflow")]]:
            with self.subTest(bad=type(bad)), self.assertRaises(ValueError):
                chains771.check_chains(bad, self.dims)

    def test_pitch_count_and_signed_offsets(self):
        rows = [
            chain(right=["add", ["mul", "$pitch", 4], ["mul", "$end", 2]]),
            chain("Datum", 8, ["add", "$end", "$gap"]),
            chain("Half", ["div", ["sub", "$length", 20], 2], 40),
        ]
        before = copy.deepcopy((rows, self.dims))
        self.assertEqual(self.check(*rows), 3)
        self.assertEqual((rows, self.dims), before)

    def test_boundary_and_diagnostic(self):
        self.check(chain(right=99.98, tolerance=.02),
                   chain("Sum", ["add", "$end", .2], ["add", 10.1, .1]),
                   chain("Offset", ["sub", 10000, 9999.98], ["mul", 0, "$end"], .02))
        for gap in (-.021, .021):
            with self.subTest(gap=gap), self.assertRaisesRegex(
                ValueError, r"chain 2 \(Overall\).*delta=0\.02.*tolerance=0\.02 mm"
            ):
                self.check(chain(), chain("Overall", right=100+gap, tolerance=.02))
        with self.assertRaises(ValueError):
            self.check(chain(right=100.0000001))

    def test_bad_label_and_schema(self):
        for bad in [True, 1, "", "   ", "a\n", "x"*65]:
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                self.check(chain(bad))
        with self.assertRaises(ValueError):
            self.check(chain(), chain(" pitch "))
        for bad in [None, {}, dict(chain(), extra=1), {"name":"a"}]:
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                self.check(bad)

    def test_bad_tolerance(self):
        for bad in [-.001, True, "0", None, float("nan"), float("inf"), 10001, 10**4096]:
            with self.assertRaisesRegex(ValueError, "tolerance_mm"):
                self.check(chain(tolerance=bad))

    def test_invalid_expressions_and_unlinked_equality(self):
        for bad in ["$missing", True, ["div", 5, 0], ["pow", 2, 2],
                    ["mul", 9999, 9999], {}, float("inf"), "pitch"]:
            with self.subTest(bad=bad), self.assertRaisesRegex(ValueError, "chain 1"):
                self.check(chain(right=bad))
        with self.assertRaisesRegex(ValueError, "link"):
            self.check(chain(left=100, right=["mul", 50, 2]))

    def test_total_expression_cost(self):
        deep = "$length"
        for _ in range(17):
            deep = ["add", deep, 0]
        with self.assertRaisesRegex(ValueError, "budget"):
            self.check(chain(left=deep))
        wide = 0
        for _ in range(8):
            wide = ["add", wide, wide]
        with self.assertRaisesRegex(ValueError, "budget"):
            self.check(*(chain(str(i), left=["add", wide, "$length"]) for i in range(40)))
