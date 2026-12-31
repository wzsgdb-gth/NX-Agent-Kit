"""Exercise shape pattern plans without an installed or running NX."""
from pathlib import Path
import unittest
from unittest.mock import patch

import serve
import workbuddy_pattern66 as adapter


class PatternPlan(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.args = dict(count=4, shape=dict(kind="cyl", d=8, h=20, origin=[30, 0, -2]))

    def points(self, result, expected):
        self.assertEqual(len(result["origins_mm"]), len(expected))
        for point, target in zip(result["origins_mm"], expected):
            for a, b in zip(point, target):
                self.assertAlmostEqual(a, b)

    def test_full(self):
        result = adapter.plan(self.args)
        self.points(result, [[30, 0, -2], [0, 30, -2], [-30, 0, -2], [0, -30, -2]])
        self.assertEqual(result["seed"]["tool"], "nx_cylinder")
        self.assertEqual(result["copy"]["tool"], "nx_circular_pattern")
        self.assertNotIn("body_id", result["copy"]["arguments"])
        self.assertFalse(result["submitted"])

    def test_partial_reversed_axis_and_start(self):
        shape = dict(kind="cone", d1=8, d2=2, h=10, origin=[4, 5, 6], dir=[0, 1, 0])
        result = adapter.plan(dict(count=3, shape=shape, center=[4, 2, 6],
                                   axis=[-2, 0, 0], start_angle=90, angle=-180))
        self.points(result, [[4, 2, 3], [4, 5, 6], [4, 2, 9]])
        self.assertFalse(result["copy"]["arguments"]["reverse"])
        self.assertAlmostEqual(result["seed"]["arguments"]["dir"][2], -1)
        self.assertEqual(shape["origin"], [4, 5, 6])

    def test_linear(self):
        shape = dict(kind="box", l=1, w=2, h=3)
        result = adapter.plan(dict(count=3, shape=shape, type="linear", step=[0, -8, 0]))
        self.points(result, [[0, 0, 0], [0, -8, 0], [0, -16, 0]])
        self.assertEqual(result["copy"]["arguments"],
                         dict(direction="Y", count=3, spacing=8, reverse=True))

    def test_tube(self):
        shape = dict(kind="tube", od=15, id=6, h=4, origin=[20, 10, 0])
        result = adapter.plan(dict(self.args, shape=shape, angle=-360))
        self.assertTrue(result["copy"]["arguments"]["reverse"])
        self.assertEqual(result["seed"]["tool"], "nx_tube")

    def test_reject_before_side_effects(self):
        for change in (dict(operation="subtract"), dict(target="prev"), dict(count=True),
                       dict(count=33), dict(unknown=0), dict(axis=[1, 1, 0]), dict(axis=[0]*3),
                       dict(shape=dict(kind="sphere", d=5)), dict(angle=359.9999999),
                       dict(shape=dict(kind="box", l=1, w=2, h=3)), dict(angle=0),
                       dict(shape=dict(self.args["shape"], d=True)), dict(angle=float("inf")),
                       dict(type="linear", step=[0]*3), dict(type="linear", step=[1, 1, 0]),
                       dict(type="linear", step=[0, 0, 100000]), dict(start_angle=False),
                       dict(shape=dict(self.args["shape"], operation="create")),
                       dict(shape=dict(d=2, h=3)), dict(shape="{}"), dict(step=[1, 0, 0])):
            with self.subTest(change=change), self.assertRaises(ValueError):
                adapter.validate_inputs("nx_pattern_plan", dict(self.args, **change))

    async def test_registered_plan_never_stages(self):
        server = serve.StrictMenu("pattern_test")
        adapter.register(server, Path.cwd(), None)
        self.assertEqual({t.name for t in await server.list_tools()}, adapter.NAMES)
        with patch("task_journal.stage", side_effect=AssertionError):
            response = await server.call_tool("nx_pattern_plan", self.args)
        result = response[1] if isinstance(response, tuple) else response
        self.assertEqual(result["state"], "plan_only")
        self.assertEqual(result["copy"]["requires"], "body_id")
