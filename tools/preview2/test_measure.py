"""Preview 03 measurement contract. Isolated tests never contact NX."""
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import measure


def sample(**changes):
    return {"units": "mm", "solid_count": 1, "bounds": [-20, -15, -10, 20, 15, 10],
            **changes}


class Normalize(unittest.TestCase):
    def test_offset_mm(self):
        result = measure.normalize(sample(solid_count=10000, bounds=[-3, 12, 5, 37, 42, 25]))
        self.assertEqual(result["size_mm"], [40, 30, 20])
        self.assertEqual(result["solid_count"], 10000)
        self.assertEqual(result["units"], "mm")

    def test_inches(self):
        result = measure.normalize(sample(units="in", bounds=[-0.5, 2, -4, 0.5, 4, -3.75]))
        self.assertEqual(result["units"], "in")
        self.assertEqual(len(result["size_mm"]), 3)
        for value, expected in zip(result["size_mm"], [25.4, 50.8, 6.35]):
            self.assertAlmostEqual(value, expected)

    def test_empty_part_has_no_extents(self):
        result = measure.normalize(sample(solid_count=0, bounds=None))
        self.assertIsNone(result["size_mm"])
        self.assertEqual(result["solid_count"], 0)

    def test_strict_payload(self):
        for data in (None, [], {}, {"solid_count": 0, "units": "mm"}, sample(extra=True),
                     sample(units="cm"), sample(units=None), sample(units=True)):
            with self.subTest(data=data), self.assertRaises(ValueError):
                measure.normalize(data)

    def test_reject_count_mismatch(self):
        for count in (-1, 0, 10001, True, 1.0, "1", None):
            with self.subTest(count=count), self.assertRaises(ValueError):
                measure.normalize(sample(solid_count=count))

    def test_invalid_extents(self):
        for bounds in (None, [], [0]*5, [0]*7, "000123", [0, 0, 0, 3, 2, -1],
                       [0, None, 0, 1, 2, 3], [False, 0, 0, 1, 2, 3],
                       [0, 0, 0, "1", 2, 3], [0, 0, 0, float("inf"), 2, 3],
                       [0, float("nan"), 0, 1, 2, 3], [-1e308, 0, 0, 1e308, 2, 3]):
            with self.subTest(bounds=bounds), self.assertRaises(ValueError):
                measure.normalize(sample(bounds=bounds))


class Foreground(unittest.TestCase):
    def setUp(self):
        self.root = Path(__file__).resolve().parent
        self.status = self.enterContext(patch.object(measure.probe, "status"))
        self.good = dict(connected=True, work_part=True, units="mm", body_count=2,
                         units_api="verified", bodies_api="verified",
                         next_action="read_only_ready", measurement=sample())

    def test_solids_exclude_sheet_bodies(self):
        self.status.return_value = self.good
        result = measure.foreground(self.root, 17)
        self.status.assert_called_once_with(self.root, 17, detail=True, measure=True)
        self.assertEqual(result["solid_count"], 1)
        self.assertEqual(result["size_mm"], [40, 30, 20])

    def reject(self, data):
        self.status.return_value = data
        with self.assertRaises(ValueError):
            measure.foreground(self.root, 17)
        self.status.assert_called_once()

    def test_switched_part(self):
        self.reject(dict(connected=False, next_action="recheck_session_and_part"))

    def test_unauthorized(self):
        self.reject(dict(next_action="check_read_only_grant"))

    def test_old_bridge(self):
        self.reject({k: v for k, v in self.good.items() if k != "measurement"})

    def test_conflicting_units(self):
        self.reject(dict(self.good, measurement=sample(units="in")))

    def test_impossible_solid_count(self):
        self.reject(dict(self.good, measurement=sample(solid_count=3)))


if __name__ == "__main__":
    unittest.main()
