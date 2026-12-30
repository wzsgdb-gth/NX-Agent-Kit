"""Independent fixtures for the differential checker. No dependency on V1 or NX."""
from copy import deepcopy
import json
import math
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from parity import cases, compare


class Parity(unittest.TestCase):
    def setUp(self):
        # One reverse roller revolution, two positive motor revolutions, in one second.
        self.args = dict(roller_diameter_mm=10, surface_speed_mm_s=-10*math.pi, duration_s=1,
                         reduction_ratio=2, transmission="crossed_belt", sample_count=3)
        self.reply = {"ok": True, "result": dict(
            scope="ideal_kinematics_only_not_NX_motion_simulation",
            roller_rpm=-60., roller_angular_speed_rad_s=-math.tau, motor_rpm=120.,
            reduction_ratio_abs_motor_over_roller=2., transmission="crossed_belt",
            rotation_sign_motor_relative_to_roller=-1, surface_speed_mm_s=-10*math.pi,
            travel_mm=-10*math.pi, coordinate_convention="+Y axis",
            samples=[dict(time_s=t, roller_angle_deg=-360*t, package_x_mm=-10*math.pi*t)
                     for t in (0, .5, 1)],
            assumptions=["no slip"], physical_conveying_verified=False, not_checked=["traction"])}

    def test_cases_are_portable_and_cover_boundaries(self):
        requests = cases()
        self.assertEqual(json.loads(json.dumps(requests, allow_nan=False)), requests)
        self.assertIn({}, requests)
        for drive in ("direct", "chain", "open_belt", "external_gear_pair", "crossed_belt"):
            speeds = [r["surface_speed_mm_s"] for r in requests if r.get("transmission") == drive
                      and "surface_speed_mm_s" in r]
            self.assertTrue(min(speeds) < 0 < max(speeds))
            self.assertIn(0, speeds)
        self.assertTrue({1, 2, 1000, 1001} <= {r.get("sample_count") for r in requests})

    def test_roundoff(self):
        other = deepcopy(self.reply)
        other["result"]["motor_rpm"] += 1e-12
        self.assertIsNone(compare(self.args, self.reply, other))

    def test_differences_in_every_field(self):
        for key in self.reply["result"]:
            with self.subTest(key=key), self.assertRaises(ValueError):
                other = deepcopy(self.reply)
                del other["result"][key]
                compare(self.args, self.reply, other)
        for change in (dict(extra=True), dict(not_checked=["friction"]),
                       dict(assumptions=["different"]), dict(coordinate_convention="reversed")):
            other = deepcopy(self.reply)
            other["result"].update(change)
            with self.assertRaises(ValueError):
                compare(self.args, self.reply, other)

    def test_shared_physics_errors(self):
        for change in (dict(motor_rpm=-120), dict(roller_rpm=60), dict(travel_mm=-10),
                       dict(physical_conveying_verified=0), dict(surface_speed_mm_s=math.inf),
                       dict(roller_angular_speed_rad_s=math.nan), dict(transmission="chain")):
            other = deepcopy(self.reply)
            other["result"].update(change)
            with self.subTest(change=change), self.assertRaises(ValueError):
                compare(self.args, other, other)
        for field in ("time_s", "roller_angle_deg", "package_x_mm"):
            other = deepcopy(self.reply)
            other["result"]["samples"][1][field] += 0.01
            with self.assertRaises(ValueError):
                compare(self.args, other, other)

    def test_errors_and_unknown_args(self):
        bad = dict(sample_count=1)
        failure = dict(ok=False, error=dict(code="NX_INVALID_ARGUMENT", message="invalid count"))
        self.assertIsNone(compare(bad, failure, failure))
        other = deepcopy(failure)
        other["error"]["message"] = "another message"
        for args, left, right in ((bad, failure, other), (bad, failure, self.reply),
                                  (bad, self.reply, self.reply), ({}, failure, failure),
                                  (dict(units="mm"), failure, failure), (bad, {}, {})):
            with self.assertRaises(ValueError):
                compare(args, left, right)


if __name__ == "__main__":
    unittest.main()
