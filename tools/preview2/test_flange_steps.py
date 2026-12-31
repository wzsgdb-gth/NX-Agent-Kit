"""Independent geometry checks. No NX, MCP, or repository-specific helpers."""
import math
from pathlib import Path
import sys
import unittest

if __package__:
    from .flange_steps import steps
else:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from flange_steps import steps


class FlangeSteps(unittest.TestCase):
    def setUp(self):
        self.params = dict(od=80, id=30, h=10, pcd=60, hole_d=8, count=4)

    def test_exact_four_hole_sequence(self):
        seq = steps(self.params)
        self.assertEqual(len(seq), 6)
        self.assertEqual(seq[0], dict(op="create", origin_mm=[0, 0, 0],
                                      diameter_mm=80, height_mm=10))
        self.assertEqual(seq[1], dict(op="subtract", origin_mm=[0, 0, -1],
                                      diameter_mm=30, height_mm=12))
        for step, center in zip(seq[2:], [[30, 0], [0, 30], [-30, 0], [0, -30]]):
            self.assertEqual(step, dict(op="subtract", origin_mm=center + [-1],
                                        diameter_mm=8, height_mm=12))

    def test_pattern_and_cut_depth(self):
        for count in (2, 3, 5, 6, 7, 32):
            for height in (0.01, 3.25, 99998):
                with self.subTest(count=count, h=height):
                    seq = steps(dict(self.params, count=count, h=height, hole_d=2))
                    self.assertEqual(len(seq), count + 2)
                    for item in seq[1:]:
                        self.assertEqual(item["origin_mm"][2], -1)
                        self.assertAlmostEqual(item["height_mm"] - 1, height + 1)
                    for i, item in enumerate(seq[2:]):
                        x, y, _ = item["origin_mm"]
                        self.assertAlmostEqual(math.hypot(x, y), 30)
                        self.assertAlmostEqual(math.atan2(y, x) % math.tau,
                                               math.tau * i / count)

    def test_volume_only_counts_material_inside_blank(self):
        blank, *cuts = steps(self.params)
        top = blank["height_mm"]
        removed = 0
        for cut in cuts:
            z = cut["origin_mm"][2]
            inside = min(top, z + cut["height_mm"]) - max(0, z)
            removed += math.pi * (cut["diameter_mm"] / 2) ** 2 * inside
        volume = math.pi * (blank["diameter_mm"] / 2) ** 2 * top - removed
        self.assertAlmostEqual(volume, 13110 * math.pi)

    def test_fresh_steps_and_no_mutation(self):
        original = self.params.copy()
        seq = steps(self.params)
        seq[1]["origin_mm"][2] = 77
        self.assertEqual(seq[2]["origin_mm"][2], -1)
        self.assertEqual(steps(self.params)[1]["origin_mm"][2], -1)
        self.assertEqual(self.params, original)

    def test_reject_invalid_geometry(self):
        for change in ({"count": True}, {"count": 32}, {"h": 99999},
                       {"pcd": 38}, {"pcd": 72}, {"hole_d": float("nan")},
                       {"units": "mm"}):
            with self.subTest(change=change), self.assertRaises(ValueError):
                steps(dict(self.params, **change))


if __name__ == "__main__":
    unittest.main()
