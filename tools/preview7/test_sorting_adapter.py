"""Independent timing and validation checks for the standalone sorting adapter."""
import json
from pathlib import Path
import sys
import unittest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import sorting_adapter as api


class Sorting(unittest.TestCase):
    def plan(self, **args):
        response = api.call(args)
        self.assertEqual(set(response), {"ok", "result"}, response)
        self.assertIs(response["ok"], True)
        json.dumps(response, allow_nan=False)
        return response["result"]

    def reject(self, args, message):
        self.assertEqual(api.call(args), {"ok": False, "error": {
            "code": "NX_INVALID_ARGUMENT", "message": message}})

    def test_published_defaults(self):
        schema = json.loads((HERE / "sorting.json").read_bytes())
        self.assertEqual(schema["name"], "nx_sorting_cycle_plan")
        fields = schema["inputSchema"]["properties"]
        self.assertEqual(len(fields), 10)
        plan = self.plan()
        self.assertEqual(plan, self.plan(**{k: v["default"] for k, v in fields.items()}))
        self.assertTrue(plan["timing_feasible"])
        self.assertFalse(plan["physical_sorting_verified"])
        self.assertEqual(plan["warnings"], [])
        self.assertEqual(len(plan["schedule"]), 5)
        self.assertEqual(plan["arrival_interval_s"], 1)
        self.assertAlmostEqual(plan["pusher_cycle_s"], .75)
        self.assertAlmostEqual(plan["sensor_lead_margin_s"], 1.85)
        self.assertAlmostEqual(plan["recovery_margin_s"], .25)
        self.assertEqual(plan["minimum_gap_mm"], 175)
        self.assertEqual(plan["minimum_sensor_distance_mm"], 75)
        self.assertEqual(plan["input_rate_per_min"], 60)
        self.assertEqual(plan["ideal_pusher_capacity_per_min"], 80)

    def test_latency_and_exact_boundary(self):
        args = dict(belt_speed_mm_s=8, package_length_mm=4, gap_mm=4, sensor_distance_mm=2,
                    stroke_mm=2, extend_speed_mm_s=8, return_speed_mm_s=8,
                    latency_s=.25, hold_s=.25, package_count=2)
        p = self.plan(**args)
        self.assertEqual(p["pusher_cycle_s"], 1.0)
        self.assertTrue(p["timing_feasible"])
        self.assertEqual(p["sensor_lead_margin_s"], 0)
        self.assertEqual(p["recovery_margin_s"], 0)
        self.assertEqual(p["schedule"][0], dict(package=1, sensor_front_time_s=0,
                         command_time_s=0, extension_start_time_s=.25, full_extension_time_s=.5,
                         return_start_time_s=.75, home_time_s=1))
        self.assertEqual(p["schedule"][1]["command_time_s"], p["schedule"][0]["home_time_s"])
        late = self.plan(**dict(args, latency_s=.375))
        self.assertEqual(late["schedule"][0]["command_time_s"], -.125)
        self.assertFalse(late["timing_feasible"])
        self.assertEqual(len(late["warnings"]), 2)
        self.assertTrue(late["warnings"][0].startswith("Sensor lead"))
        self.assertTrue(late["warnings"][1].startswith("Pusher cannot"))

    def test_schedule_range(self):
        plan = self.plan(package_count=1000, latency_s="0.125", hold_s="0", belt_speed_mm_s="250")
        self.assertEqual(len(plan["schedule"]), 1000)
        for i, row in enumerate(plan["schedule"]):
            self.assertEqual(row["package"], i+1)
            self.assertEqual(row["sensor_front_time_s"], i*2)
            self.assertAlmostEqual(row["extension_start_time_s"]-row["command_time_s"], .125)
            self.assertAlmostEqual(row["home_time_s"]-row["full_extension_time_s"], .3)
        one = self.plan(package_count=1, gap_mm=0, sensor_distance_mm=0)
        self.assertEqual(len(one["warnings"]), 2)
        self.assertEqual(len(one["schedule"]), 1)
        self.plan(stroke_mm=1e-20, extend_speed_mm_s=1e15)

    def test_error_precedence(self):
        for args in [None, [], {"extra": True}]:
            self.reject(args, "Invalid sorting planner arguments.")
        for bad in [True, None, "1 m/s", [], 10**500]:
            self.reject(dict(belt_speed_mm_s=bad, package_count=0),
                        "Sorting parameters must be finite numbers in mm and seconds.")
        for bad in ["NaN", float("inf"), "-1e999"]:
            self.reject(dict(hold_s=bad, package_length_mm=0), "Sorting parameters must be finite.")
        for key in ["gap_mm", "latency_s", "hold_s", "sensor_distance_mm", "belt_speed_mm_s",
                    "package_length_mm", "extend_speed_mm_s", "stroke_mm", "return_speed_mm_s"]:
            self.reject({key: -1, "package_count": 0},
                        "Speeds, package length and stroke must be positive; other values nonnegative.")
        for n in [0, 1001, 1.0, "1", True, None]:
            self.reject(dict(package_count=n), "package_count must be an integer in 1..1000.")

    def test_distinct_overflow_errors(self):
        for args in [dict(belt_speed_mm_s=5e-324), dict(hold_s=1e308),
                     dict(package_length_mm=1e308, gap_mm=1e308),
                     dict(stroke_mm=5e-324, latency_s=0, hold_s=0)]:
            self.reject(args, "Parameters exceed the supported numerical range.")
        for args in [dict(stroke_mm=1e-310, latency_s=0, hold_s=0),
                     dict(package_length_mm=1e-310, gap_mm=0),
                     dict(belt_speed_mm_s=1, package_length_mm=1e308, gap_mm=0,
                          sensor_distance_mm=5e307, package_count=1)]:
            self.reject(args, "Schedule exceeds the supported numerical range.")


if __name__ == "__main__":
    unittest.main()
