"""Offline contract tests for the positive-X stepped shaft."""
import ast
import json
import math
from pathlib import Path
import sys
import unittest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import plan
import prepare
import shaft_spec as shaft


def encode(request):
    return json.dumps(request, allow_nan=False).encode()


class Shaft(unittest.TestCase):
    def setUp(self):
        self.raw = (HERE / "shaft.json").read_bytes()
        self.request = json.loads(self.raw)
        self.params = self.request["params"]
        self.rows = [[0, 0, 20, 0, 10, 1], [0, 0, 12, 10, 30, 1]]

    def test_example_and_steps(self):
        actual = plan.evaluate(self.raw)
        self.assertEqual(actual["status"], "validated")
        expected = actual["plan"]["expected"]
        self.assertEqual(expected["bounds_mm"], [0, -10, -10, 30, 10, 10])
        self.assertEqual(expected["size_mm"], [30, 20, 20])
        self.assertEqual(expected["solid_count"], 1)
        self.assertAlmostEqual(expected["volume_mm3"], 1720*math.pi)
        for engine in ("foreground", "background"):
            result = prepare.prepare(self.raw, engine)
            self.assertEqual(result["status"], "prepared")
            self.assertIs(result["authorized"], False)
            self.assertIs(result["retry_allowed"], False)
            self.assertEqual(result["changes"], [])
            self.assertEqual(result["steps"], [
                dict(op="create", origin_mm=[0, 0, 0], diameter_mm=20, height_mm=10),
                dict(op="unite", origin_mm=[10, 0, 0], diameter_mm=12, height_mm=20)])
            if engine == "foreground":
                self.assertEqual(result["payload"], {"step": "shaft"})
            else:
                self.assertEqual(result["payload"], dict(shape="shaft", params=self.params))

    def test_inches_and_nonadjacent_equal_diameters(self):
        rows = [{"d": 1, "l": 0.5}, {"d": 2, "l": 1}, {"d": 1, "l": 0.25}]
        raw = encode(dict(self.request, units="in", params=dict(segments=rows)))
        result = prepare.prepare(raw, "background")
        self.assertEqual(result["status"], "prepared")
        self.assertEqual(result["plan"]["units"], "mm")
        self.assertEqual(result["payload"]["params"]["segments"][1], {"d": 50.8, "l": 25.4})
        self.assertAlmostEqual(result["steps"][2]["origin_mm"][0], 38.1)
        self.assertAlmostEqual(result["plan"]["expected"]["size_mm"][0], 44.45)
        self.assertEqual(result["plan"]["expected"]["size_mm"][1:], [50.8, 50.8])
        rejected = prepare.prepare(raw, "foreground")
        self.assertEqual(rejected["error"], "unsupported_geometry")
        self.assertIsNone(rejected["payload"])
        self.assertEqual(rejected["steps"], [])

    def test_segment_limits(self):
        for size in (0, 1, 2, 8, 9):
            segments = [dict(d=20+i, l=1) for i in range(size)]
            result = plan.evaluate(encode(dict(self.request, params=dict(segments=segments))))
            self.assertEqual(result["status"], "validated" if 2 <= size <= 8 else "rejected")
        limit = dict(segments=[dict(d=20, l=50000), dict(d=20.02, l=50000)])
        self.assertEqual(shaft.expected(limit)["size_mm"][0], 100000)
        limit["segments"][1]["l"] += 0.01
        with self.assertRaises(ValueError):
            shaft.normalize(limit, "mm")

    def test_strict_dimensions_and_shoulders(self):
        for field in ("l", "d"):
            for value in (0, -1, 0.009, True, "4", math.nan, -math.inf, 100001, 10**500):
                rows = [dict(d=4, l=1), dict(d=8, l=1)]
                rows[0][field] = value
                with self.subTest(field=field, value=value), self.assertRaises(ValueError):
                    shaft.normalize(dict(segments=rows), "mm")
        for d in (20, 19.981, 20.019):
            raw = encode(dict(self.request, params=dict(segments=[dict(d=20, l=10), dict(d=d, l=20)])))
            self.assertEqual(plan.evaluate(raw)["error"], "invalid_params")
        with self.assertRaises(ValueError):
            shaft.normalize(self.params, "inch")

    def test_strict_shape_fields_and_engine(self):
        for params in (None, {}, dict(self.params, axis="z"), {"segments": [None, {}]},
                       {"segments": [dict(d=4, l=5, x=0), dict(d=10, l=20)]}):
            self.assertEqual(plan.evaluate(encode(dict(self.request, params=params)))["error"], "invalid_params")
        other = dict(self.request, operation="flange")
        self.assertEqual(plan.evaluate(encode(other))["status"], "rejected")
        self.assertEqual(prepare.prepare(self.raw, "auto")["error"], "invalid_engine")

    def test_measured_order_and_boundary(self):
        self.rows[0] = [0.0006, -0.0008, 20.001, -0.001, 9.999, 1]
        self.rows[1] = [0, 0, 11.999, 10.001, 30.001, 1]
        measured = shaft.verify(self.rows[::-1], self.params)
        self.assertEqual(measured, self.rows)
        self.assertIsNot(measured[0], self.rows[0])

    def test_reject_wrong_axis_diameter_or_segment(self):
        for rows in (None, self.rows[:1], self.rows*2, self.rows[:1]*2):
            with self.assertRaises(ValueError):
                shaft.verify(rows, self.params)
        first = self.rows[0]
        for bad in ([0.0009, 0.0009, 20, 0, 10, 1], first[:-1], first+[0], None):
            with self.assertRaises(ValueError):
                shaft.verify([bad, self.rows[1]], self.params)
        for index, value in ((2, 20.0011), (3, -0.002), (4, 9.998), (5, -1), (5, True),
                             (5, 1.0), (1, math.nan), (2, 10**500), (0, False)):
            row = first.copy()
            row[index] = value
            with self.assertRaises(ValueError):
                shaft.verify([row, self.rows[1]], self.params)

    @unittest.skipIf(sys.version_info < (3, 9), "feature_version tuple requires Python 3.9+")
    def test_python37_syntax(self):
        for name in ("shaft_spec.py", "plan.py", "prepare.py"):
            ast.parse((HERE / name).read_text(encoding="utf8"), feature_version=(3, 7))


if __name__ == "__main__":
    unittest.main()
