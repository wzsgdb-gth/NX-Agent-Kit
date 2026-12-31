"""Offline tests for drawing feature expansion. No NX or GUI required."""
import ast
from copy import deepcopy
from pathlib import Path
from unittest import TestCase

import operations771 as ops


DIMS = {"W": 80, "H": 40, "T": 8, "D": 10, "pitch": 30}
BASE = dict(stage="Plate", mode="add", axis="Z", start=0, end="$T",
            shape="box", rect=[0, 0, "$W", "$H"])
DRILL = dict(stage="Drill", mode="cut", axis="Z", start=-1, end=["add", "$T", 1],
             shape="cyl", center=[10, 20], radius=["div", "$D", 2])
RIB = dict(stage="Rib", mode="add", axis="Y", start=1, end=4,
           shape="poly", points=[[1, 7], [4, 7], [4, 12], [1, 12, 2.5, 13.5]])


class Operations771(TestCase):
    def test_nx_python_syntax(self):
        ast.parse(Path(ops.__file__).read_bytes(), feature_version=(3, 7))

    def test_linked_rect_drill_and_no_mutation(self):
        steps = [BASE, dict(DRILL, repeat={"count": 3, "delta": ["$pitch", 0, 0]})]
        before = deepcopy(steps)
        plan = ops.compile_steps(steps, DIMS)
        self.assertEqual(plan[0], ("Plate", "add", "poly", "Z", 0, 8,
                                   [(0, 0), (80, 0), (80, 40), (0, 40)]))
        self.assertEqual([op[6] for op in plan[1:]], [10, 40, 70])
        self.assertEqual(plan[2], ("Drill", "cut", "cyl", "Z", -1, 9, 40, 20, 5))
        self.assertEqual(ops.compile_steps(steps, dict(DIMS, T=5, D=6))[2][5:], (6, 40, 20, 3))
        plan[0][-1].clear()
        self.assertEqual(steps, before)
        self.assertEqual(len(ops.compile_steps(steps, DIMS)[0][-1]), 4)

    def test_axis_offsets(self):
        for axis, expected in [("X", (0, 10, 12, 23)), ("Y", (1, 11, 11, 23)),
                               ("Z", (2, 12, 11, 22))]:
            drill = dict(DRILL, axis=axis, repeat={"count": 2, "delta": [1, 2, 3]})
            self.assertEqual(ops.compile_steps([BASE, drill], DIMS)[2][4:8], expected)

    def test_reflect_axial_bounds_and_arc_midpoint(self):
        for axis, expected in [("X", (1, 12, -.5, 13.5)), ("Y", (1, 12, 2.5, 13.5)),
                               ("Z", (1, -10, 2.5, -11.5))]:
            rib = dict(RIB, mirror={"axis": axis, "at": 1})
            reflected = ops.compile_steps([BASE, rib], DIMS)[2]
            self.assertEqual(reflected[6][-1], expected)
            self.assertEqual(reflected[4:6], (-2, 1) if axis == "Y" else (1, 4))

    def test_radial_array_nonzero_origin(self):
        drill = dict(DRILL, repeat={"count": 4, "center": [20, 20]})
        plan = ops.compile_steps([BASE, drill], DIMS)
        self.assertEqual(len(plan), 5)
        for op, (u, v) in zip(plan[1:], [(10, 20), (20, 10), (30, 20), (20, 30)]):
            self.assertAlmostEqual(op[6], u)
            self.assertAlmostEqual(op[7], v)
        rib = dict(RIB, repeat={"count": 2, "center": [5, 0]})
        self.assertEqual(ops.compile_steps([rib], DIMS)[1][4:6], (1, 4))
        point = ops.compile_steps([rib], DIMS)[1][-1][-1]
        for actual, expected in zip(point, [9, -12, 7.5, -13.5]):
            self.assertAlmostEqual(actual, expected)

    def test_strict_values(self):
        for dims in ({}, {"pi": 3}, {"W": True}, {"bad name": 12}, dict(DIMS, v=float("nan"))):
            with self.assertRaises(ValueError):
                ops.compile_steps([BASE], dims)
        expression = 1
        for _ in range(18):
            expression = ["sub", expression, 0]
        for value in ("untrusted", "$missing", float("inf"), 1e6, {}, False, expression,
                      ["div", 5, 0], ["sub", 5, 0, 1], ["mul", 100, 101], ["eval", 2, 3]):
            with self.assertRaises(ValueError):
                ops.compile_steps([dict(BASE, end=value)], DIMS)
        step = dict(BASE, end=["div", ["mul", "$T", ["sub", "$W", "$H"]], 20])
        self.assertEqual(ops.compile_steps([step], DIMS)[0][5], 16)

    def test_bad_geometry(self):
        for points in ([[0, 0], [1, 1], [0, 1], [1, 0]], [[0, 0], [1, 0], [0, 0]],
                       [[0, 0], [1, 0, .5, 0], [0, 2]], [[0, 0], [2, 0], [1, 0], [0, 2]],
                       [[1, 0, 2, 3], [0, 0], [1, 2]], [[0, 0], [1, 1]]):
            with self.assertRaises(ValueError):
                ops.compile_steps([dict(RIB, points=points)], DIMS)
        for extra in ({"stage": "  "}, {"stage": "A\nB"}, {"script": "x"}, {"shape": "mesh"},
                      {"axis": "ZX"}, {"radius": -1}, {"center": [1]}, {"end": -1}):
            with self.assertRaises(ValueError):
                ops.compile_steps([BASE, dict(DRILL, **extra)], DIMS)
        with self.assertRaises(ValueError):
            ops.compile_steps([DRILL], DIMS)
        with self.assertRaises(ValueError):
            ops.compile_steps([dict(BASE, rect=[0, 0, 0, 1])], DIMS)

    def test_bounded_expansion_and_symmetry(self):
        repeat = {"count": 2, "delta": [1, 0, 0]}
        for params in (dict(repeat=repeat, mirror={"axis": "X", "at": 0}),
                       dict(repeat=dict(repeat, count=33)), dict(repeat=dict(repeat, count=True)),
                       dict(repeat=dict(repeat, delta=[0, 0, 0])), dict(repeat=dict(repeat, delta=[9999, 0, 0])),
                       dict(repeat={"count": 4, "center": [10, 20]}),
                       dict(mirror={"axis":"X", "at":10}), dict(mirror={"axis":"Q", "at":1})):
            with self.assertRaises(ValueError):
                ops.compile_steps([BASE, dict(DRILL, **params)], DIMS)
        with self.assertRaises(ValueError):
            ops.compile_steps([dict(BASE, mirror={"axis":"Y", "at":20})], DIMS)
        with self.assertRaises(ValueError):
            ops.compile_steps([BASE] + [dict(DRILL, repeat=dict(repeat, count=32))] * 7, DIMS)
