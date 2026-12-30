"""Offline compatibility tests. No NX or V1 imports."""
import json
import math
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import roller_adapter as adapter


class Roller(unittest.TestCase):
    def plan(self, **kwargs):
        reply = adapter.call(kwargs)
        self.assertTrue(reply["ok"], reply)
        self.assertEqual(set(reply), {"ok", "result"})
        json.dumps(reply, allow_nan=False)
        return reply["result"]

    def invalid(self, args, message):
        self.assertEqual(adapter.call(args), {"ok": False, "error": {
            "code": "NX_INVALID_ARGUMENT", "message": message}})

    def test_defaults(self):
        p = self.plan()
        self.assertEqual(p["scope"], "ideal_kinematics_only_not_NX_motion_simulation")
        self.assertEqual(p["roller_angular_speed_rad_s"], 20)
        self.assertAlmostEqual(p["roller_rpm"], 600 / math.pi)
        self.assertEqual(p["motor_rpm"], p["roller_rpm"] * 10)
        self.assertEqual(p["reduction_ratio_abs_motor_over_roller"], 10)
        self.assertEqual(p["transmission"], "chain")
        self.assertEqual(p["surface_speed_mm_s"], 500)
        self.assertEqual(p["travel_mm"], 1000)
        self.assertEqual(len(p["samples"]), 5)
        self.assertEqual(p["samples"][1], dict(time_s=.5, package_x_mm=250, roller_angle_deg=1800/math.pi))
        self.assertIs(p["physical_conveying_verified"], False)
        self.assertEqual(len(p["assumptions"]), 4)
        self.assertEqual(len(p["not_checked"]), 5)
        self.assertIn("+X", p["coordinate_convention"])

    def test_direction_and_signed_motion(self):
        for name in ("direct", "chain", "open_belt", "external_gear_pair", "crossed_belt"):
            sign = -1 if name in ("external_gear_pair", "crossed_belt") else 1
            for speed in (-300, 0, 20):
                p = self.plan(transmission=name, roller_diameter_mm="20", surface_speed_mm_s=str(speed),
                              reduction_ratio="1", duration_s="0.5", sample_count=2)
                self.assertEqual(p["rotation_sign_motor_relative_to_roller"], sign)
                self.assertEqual(p["motor_rpm"], p["roller_rpm"] * sign)
                self.assertEqual(p["samples"][-1]["package_x_mm"], speed / 2)
                self.assertEqual(p["roller_angular_speed_rad_s"], speed / 10)

    def test_sampling_and_finite_extremes(self):
        for n in (2, 100, 101, 1000):
            p = self.plan(sample_count=n, roller_diameter_mm=1e-12, surface_speed_mm_s=1e14,
                          duration_s=1e-15, reduction_ratio=1e16)
            self.assertEqual(len(p["samples"]), n)
            for i, row in enumerate(p["samples"]):
                fraction = i/(n-1)
                self.assertEqual(row["time_s"], 1e-15 * fraction)
                self.assertEqual(row["package_x_mm"], p["travel_mm"] * fraction)
        self.assertEqual(self.plan(surface_speed_mm_s=0, duration_s=1e308)["samples"][-1]["time_s"], 1e308)

    def test_rejections_in_contract_order(self):
        self.invalid(dict(transmission=[], duration_s=False), "Unknown single-stage transmission type.")
        self.invalid(dict(transmission="CHAIN"), "Unknown single-stage transmission type.")
        for value in (True, None, "invalid", [], 10**500):
            self.invalid(dict(roller_diameter_mm=value), "Roller parameters must be finite numbers.")
        for args in (dict(surface_speed_mm_s="nan"), dict(duration_s=0), dict(reduction_ratio=-1),
                     dict(roller_diameter_mm=math.inf)):
            self.invalid(args, "Diameter, duration and reduction ratio must be positive and finite.")
        for count in (True, 1, 1001, 3.0, "5", None):
            self.invalid(dict(sample_count=count, transmission="direct"),
                         "sample_count must be an integer in 2..1000.")
        self.invalid(dict(transmission="direct"), "Direct coupling requires reduction_ratio=1.")
        for args in (dict(surface_speed_mm_s=1e308), dict(roller_diameter_mm=5e-324), dict(duration_s=1e308),
                     dict(reduction_ratio=1e308)):
            self.invalid(args, "Roller plan exceeds the supported numerical range.")
        for args in ([], None, {"extra": True}):
            self.invalid(args, "Invalid roller planner arguments.")


if __name__ == "__main__":
    unittest.main()
