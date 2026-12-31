"""Offline selection contract for both standalone and migration packages."""
import json
import math
from pathlib import Path
import sys
import unittest

if __package__:
    from . import solid_values as values
else:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import solid_values as values


def solid(tag="1", **fields):
    return dict({"tag": tag, "name": "", "solid": True, "faces": 1, "edges": 0,
                 "volume_mm3": 3.001, "area_mm2": 4.003, "mass_kg": 0.000001}, **fields)


def report(*rows):
    return {"count": len(rows), "bodies": list(rows)}


class SolidValues(unittest.TestCase):
    def test_tag_syntax_and_range(self):
        top = str(2**64 - 1)
        values.validate(report(solid(top)))
        for bad in (1, None, True, "0", "00", "01", "+1", "1.0", "1\n", " 1", "１",
                    str(2**64), "9"*5000):
            with self.subTest(tag=str(bad)[:24]), self.assertRaises(ValueError):
                values.validate(report(solid(bad)))
        with self.assertRaises(ValueError):
            values.validate(report(solid(), solid()))

    def test_numeric_types_ranges_and_conversion_overflow(self):
        for field in values.FIELDS:
            for bad in (10**500, math.inf, math.nan, -math.inf, -1, False, True, None, "0"):
                with self.subTest(field=field), self.assertRaises(ValueError):
                    values.validate(report(solid(**{field: bad})))
        values.validate(report(solid(mass_kg=0)))
        for bad in (dict(faces=0), dict(edges=True), dict(edges=10**500),
                    dict(area_mm2=0), dict(volume_mm3=0), dict(name="\ud800")):
            with self.assertRaises(ValueError):
                values.validate(report(solid(**bad)))

    def test_overflow_is_not_a_json_result(self):
        for field in values.FIELDS:
            data = report(solid("1", **{field: 1e308}), solid("2", **{field: 1e308}))
            with self.assertRaises(ValueError):
                values.select(data, {})
            json.dumps(values.select(data, {"tags": ["1"]}), allow_nan=False)

    def test_selection_order_precision_and_isolation(self):
        data = report(solid(), solid("2", mass_kg=0.000002), solid("3"))
        result = values.select(data, {"tags": ["2", "1"]})
        self.assertEqual([row["tag"] for row in result["bodies"]], ["2", "1"])
        total = result["total"]
        self.assertEqual((total["volume_mm3"], total["area_mm2"], total["mass_kg"]),
                         (6.002, 8.006, 0.000003))
        self.assertEqual(total["bodies_counted"], 2)
        self.assertEqual(total["sheets_excluded"], 0)
        result["bodies"][0]["name"] = "changed"
        self.assertEqual(data["bodies"][1]["name"], "")
        for tags in (None, [], ["1", "2", "3"]):
            self.assertEqual(values.select(data, {"tags": tags}), values.select(data, {}))
        self.assertNotIn("total", values.select(data, {"tags": ["1"]}))
        self.assertEqual(values.select(report(), {}), report())

    def test_strict_selection_and_32_body_limit(self):
        data = report(*(solid(str(i)) for i in range(1, 33)))
        self.assertEqual(values.select(data, {})["count"], 32)
        for args in ({"tags": ["01"]}, {"tags": [True]}, {"tags": ["1", "1"]},
                     {"tags": ["33"]}, {"tags": "1"}, {"other": 1}):
            with self.assertRaises(ValueError):
                values.select(data, args)
        with self.assertRaises(ValueError):
            values.validate(report(*data["bodies"], solid("33")))
        with self.assertRaises(ValueError):
            values.validate(dict(count=True, bodies=[solid()]))


if __name__ == "__main__":
    unittest.main()
