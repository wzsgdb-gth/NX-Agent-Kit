import math
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import measure_part as mp


class Snapshot(unittest.TestCase):
    def setUp(self):
        self.rows = [dict(tag=str(i), name="", solid=True, volume_mm3=1.2,
                          area_mm2=3.0, mass_kg=0.1, faces=3, edges=2) for i in (1, 2)]
        self.report = dict(count=2, bodies=self.rows)

    def test_selection(self):
        for tags in (None, [], ["1", "2"]):
            self.assertEqual(mp.select(self.report, {"tags": tags})["total"]["mass_kg"], 0.2)
        self.assertEqual(mp.select(self.report, {"tags": ["2", "1"]})["bodies"], self.rows[::-1])
        self.assertNotIn("total", mp.select(self.report, {"tags": ["2"]}))

    def test_invalid_arguments(self):
        for args in (None, {"path": "part.prt"}, {"tags": "1"}, {"tags": [1]},
                     {"tags": ["1", "1"]}, {"tags": ["9"]}):
            with self.assertRaises(ValueError):
                mp.select(self.report, args)

    def test_invalid_body(self):
        for change in (dict(tag="2"), dict(area_mm2=math.inf), dict(solid=False),
                       dict(mass_kg=-1), dict(faces=True), dict(volume_mm3=0)):
            with self.assertRaises(ValueError):
                mp.validate(dict(count=2, bodies=[dict(self.rows[0], **change), self.rows[1]]))

    def test_different_measurement(self):
        old = mp.select(self.report, {})
        mp.compare(self.report, old)
        old["total"]["volume_mm3"] = 0.0
        with self.assertRaises(ValueError):
            mp.compare(self.report, old)
        old = mp.select(self.report, {})
        old["bodies"][0]["mass_kg"] = 100
        with self.assertRaises(ValueError):
            mp.compare(self.report, old)

    def test_empty(self):
        self.assertEqual(mp.select({"count": 0, "bodies": []}, {}), {"count": 0, "bodies": []})
