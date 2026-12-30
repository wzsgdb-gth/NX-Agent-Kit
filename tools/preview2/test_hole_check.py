"""Offline checks for cylindrical face matching and metric tolerances."""
import math
from pathlib import Path
import sys
import unittest

if __package__:
    from .hole_check import verify
else:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from hole_check import verify


class HoleCheck(unittest.TestCase):
    def setUp(self):
        self.params = dict(od=80, id=30, h=10, pcd=60, hole_d=8, count=4)
        self.rows = [[0, 0, 80, 0, 10, 1], [0, 0, 30, 0, 10, -1],
                     [30, 0, 8, 0, 10, -1], [0, 30, 8, 0, 10, -1],
                     [-30, 0, 8, 0, 10, -1], [0, -30, 8, 0, 10, -1]]

    def reject(self, rows):
        with self.assertRaises(ValueError):
            verify(rows, self.params)

    def test_ordered_measured_values_preserved(self):
        self.rows[0][2] = 80.001
        self.rows[1][:2] = [0.0006, -0.0008]
        self.rows[2][0] = 30.0005
        self.rows[3][1] = 29.9995
        self.rows[4][2:5] = [7.999, -0.001, 10.001]
        self.rows[5][0] = 0.001
        shuffled = self.rows[::-1]
        result = verify(shuffled, self.params)
        self.assertEqual(result, self.rows)
        self.assertEqual(shuffled, self.rows[::-1])
        self.assertIsNot(result[0], self.rows[0])

    def test_non_quadrant_pattern(self):
        y = 15 * math.sqrt(3)
        rows = self.rows[:3] + [[-15, y, 8, 0, 10, -1], [-15, -y, 8, 0, 10, -1]]
        self.assertEqual(verify(rows[::-1], dict(self.params, count=3)), rows)

    def test_missing_extra_duplicate(self):
        self.reject(self.rows[:-1])
        self.reject(self.rows + self.rows[:1])
        self.reject(self.rows[:-1] + [self.rows[2].copy()])

    def test_diagonal_offset_and_pitch_diameter(self):
        for x, y in ((30.0004, 0.00095), (30.00051, 0), (29.99949, 0)):
            with self.subTest(x=x, y=y):
                self.rows[2][:2] = [x, y]
                self.reject(self.rows)

    def test_rotated_pattern_same_pitch(self):
        for row in self.rows[2:]:
            x, y = row[:2]
            row[:2] = [0.8*x - 0.6*y, 0.6*x + 0.8*y]
        self.reject(self.rows)

    def test_wrong_units(self):
        self.reject([[n/25.4 for n in row[:5]] + row[5:] for row in self.rows])

    def test_diameters_axes_orientation_and_ends(self):
        for index, row in enumerate(self.rows):
            for column, value in ((2, row[2]+0.00101), (3, -0.00101), (3, 0.00101),
                                  (4, 9.99899), (4, 10.00101), (5, -row[5]),
                                  (0, row[0]+0.00101)):
                with self.subTest(index=index, column=column, value=value):
                    rows = [r.copy() for r in self.rows]
                    rows[index][column] = value
                    self.reject(rows)

    def test_malformed_rows_and_nonfinite(self):
        for invalid in (None, tuple(self.rows), {}, []):
            self.reject(invalid)
        for invalid in (None, [], self.rows[0]+[0], tuple(self.rows[0])):
            self.reject([invalid]+self.rows[1:])
        for i in range(6):
            for invalid in (None, False, True, "1", math.nan, math.inf, -math.inf, 10**500):
                row = self.rows[0].copy()
                row[i] = invalid
                self.reject([row]+self.rows[1:])
        self.reject([[0, 0, 80, 0, 10, 1.0]]+self.rows[1:])

    def test_invalid_spec(self):
        for params in (None, {}, dict(self.params, count=True), dict(self.params, pcd=78)):
            with self.assertRaises(ValueError):
                verify(self.rows, params)


if __name__ == "__main__":
    unittest.main()
