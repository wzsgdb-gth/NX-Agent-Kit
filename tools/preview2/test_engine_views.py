"""Standalone projections and input validation, independent of any NX installation."""
import math
from pathlib import Path
import sys
import unittest

if __package__:
    from .engine_views import payload
else:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from engine_views import payload


class EngineViews(unittest.TestCase):
    def setUp(self):
        self.params = {"od": 80, "id": 30, "h": 10, "pcd": 60, "hole_d": 8, "count": 4}

    def test_fixed_flange(self):
        self.assertEqual(payload("foreground", self.params), {"step": "flange"})
        self.assertEqual(payload("foreground", dict(self.params, h=10.0)), {"step": "flange"})
        self.assertEqual(payload("background", self.params), {"shape": "flange", "params": self.params})

    def test_custom_dimensions_never_silently_rounded_or_rerouted(self):
        for key, value in dict(od=81, id=31, h=math.nextafter(10, 11), pcd=61, hole_d=9, count=6).items():
            with self.subTest(field=key):
                custom = {**self.params, key: value}
                self.assertEqual(payload("background", custom)["params"], custom)
                with self.assertRaisesRegex(ValueError, "^unsupported_geometry$"):
                    payload("foreground", custom)

    def test_detached_params(self):
        result = payload("background", self.params)
        result["params"]["count"] = 6
        self.assertEqual(self.params["count"], 4)
        self.assertEqual(payload("background", self.params)["params"]["count"], 4)

    def test_invalid_geometry(self):
        for engine in ("foreground", "background"):
            for invalid in (None, {}, {"extra": 2, **self.params}, dict(self.params, h=True),
                            dict(self.params, count=4.0), dict(self.params, pcd=32),
                            dict(self.params, h=float("nan"))):
                with self.subTest(engine=engine, params=invalid):
                    with self.assertRaisesRegex(ValueError, "^unsupported_geometry$"):
                        payload(engine, invalid)

    def test_explicit_engine_required(self):
        for value in (None, "auto", "Foreground", "background ", [], {}):
            with self.subTest(value=value):
                with self.assertRaisesRegex(ValueError, "^unsupported_engine$"):
                    payload(value, self.params)


if __name__ == "__main__":
    unittest.main()
