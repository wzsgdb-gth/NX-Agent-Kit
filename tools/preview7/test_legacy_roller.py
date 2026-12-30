"""Offline comparison tests requiring the original V1 checkout."""
import inspect
import math
import os
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

if __package__:
    from . import legacy_roller as legacy
else:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import legacy_roller as legacy


class LegacyRoller(unittest.TestCase):
    def test_real_sources(self):
        root = legacy._root()
        planner, error = legacy._load(root)
        from nx_mcp import runtime
        self.assertEqual(Path(inspect.getfile(planner)), root / "src/nx_bootstrap/nx_ext.py")
        self.assertIs(error, runtime.NXToolError)
        self.assertEqual(Path(inspect.getfile(error)).resolve(),
                         root / "third_party/nx12bridge/src/nx_mcp/runtime.py")
        self.assertEqual(legacy.call({}), {"ok": True, "result": planner(None)})

    def test_default(self):
        data = legacy.call({})["result"]
        self.assertEqual(data["travel_mm"], 1000)
        self.assertEqual(len(data["samples"]), 5)
        self.assertAlmostEqual(data["roller_rpm"], 600 / math.pi)
        self.assertIs(data["physical_conveying_verified"], False)

    def test_reverse_and_numeric_string(self):
        args = dict(transmission="external_gear_pair", surface_speed_mm_s="-20",
                    duration_s=3, sample_count=2)
        data = legacy.call(args)["result"]
        self.assertGreater(data["motor_rpm"], 0)
        self.assertLess(data["roller_rpm"], 0)
        self.assertEqual(data["samples"][-1]["package_x_mm"], -60)

    def test_exact_original_errors(self):
        planner, error = legacy._load(legacy._root())
        for args in (dict(transmission="direct"), dict(roller_diameter_mm=True),
                     dict(sample_count=1), dict(sample_count=1001), dict(duration_s=0),
                     dict(reduction_ratio=float("nan")), dict(transmission="invalid"),
                     dict(surface_speed_mm_s=1e308)):
            with self.subTest(args=args):
                with self.assertRaises(error) as caught:
                    planner(None, **args)
                self.assertEqual(legacy.call(args), {"ok": False, "error": {
                    "code": "NX_INVALID_ARGUMENT", "message": caught.exception.message}})

    def test_bad_call_shape(self):
        for args in (None, [], {"self": "unexpected"}, {"unknown": 1}, {0: 2}):
            self.assertEqual(legacy.call(args)["error"]["code"], "NX_INVALID_ARGUMENT")

    def test_explicit_root_and_missing_source(self):
        root = legacy._root()
        with patch.dict(os.environ, NXAK_V1_ROOT=str(root)):
            self.assertTrue(legacy.call({})["ok"])
        with patch.dict(os.environ, NXAK_V1_ROOT=str(root / "tools/preview7/missing-v1")):
            with self.assertRaises(FileNotFoundError):
                legacy.call({})
        with patch.dict(os.environ, NXAK_V1_ROOT="relative"):
            with self.assertRaises(ValueError):
                legacy.call({})


if __name__ == "__main__":
    unittest.main()
