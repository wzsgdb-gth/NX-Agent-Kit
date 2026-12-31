"""Parameter expansion and the existing compound geometry validation boundary."""

import ast
from copy import deepcopy
import math
from pathlib import Path
from unittest import TestCase

import background_shapes as shapes
import parametric70
from parametric70 import expand


def plate():
    return dict(
        variables=dict(width=40, length=80, height=10, bore=8),
        derived=dict(
            area=["sub", ["mul", "$width", "$length"], "$removed"],
            removed=["mul", "$pi", "$r", "$r"],
            r=["div", "$bore", 2],
        ),
        constraints=[["lt", "$bore", "$width"], ["le", ["mul", 2, "$width"], "$length"]],
        steps=[
            dict(op="box", l="$length", w="$width", h="$height"),
            dict(op="hole", x=["div", "$length", 2], y=["div", "$width", 2],
                 d="$bore", top="$height", depth="$height", through=True),
        ],
        expected_mm3=["mul", "$height", "$area"],
    )


class Parameters(TestCase):
    def test_embedded(self):
        ast.parse(Path(parametric70.__file__).read_bytes(), feature_version=(3, 7))
        self.assertEqual(shapes._load("parametric70").expand(plate()), expand(plate()))

    def test_recompute_and_compile(self):
        p = plate()
        original = deepcopy(p)
        a = expand(p)
        self.assertEqual(p, original)
        p["variables"].update(height=12, bore=4, length=100)
        b = expand(p)
        for result, length, height, radius in ((a, 80, 10, 4), (b, 100, 12, 2)):
            job, cuts, expected = shapes.recipe(dict(shape="compound", params=result))
            self.assertFalse(cuts)
            self.assertAlmostEqual(expected, (length * 40 - math.pi * radius**2) * height)
            self.assertEqual(job["steps"][1]["params"]["origin"], [length / 2, 20, height])
            self.assertEqual(job["steps"][1]["params"]["d"], radius * 2)

    def test_nested_vectors(self):
        p = plate()
        p["steps"] = [
            dict(op="extrude", vertices=[[0, 0], ["$length", 0], ["$length", "$width"],
                                         [0, "$width"]], distance="$height", reverse=False),
            dict(op="box", origin=[["sub", "$length", 5], 0, ["add", 0, 1, 3]],
                 l=6, w=40, h=7, mode="subtract"),
        ]
        p["expected_mm3"] = ["sub", ["mul", "$width", "$length", "$height"], 1200]
        result = expand(p)
        shapes.recipe(dict(shape="compound", params=result))
        self.assertEqual(result["steps"][1]["origin"], [75, 0, 4])
        result["steps"][0]["vertices"][0][0] = 100
        self.assertEqual(p["steps"][0]["vertices"][0][0], 0)

    def test_optional_fields(self):
        p = plate()
        del p["derived"], p["constraints"]
        p["expected_mm3"] = 31000
        self.assertEqual(set(expand(p)), {"steps", "expected_mm3"})

    def test_constraints(self):
        p = plate()
        p["variables"]["bore"] = 40
        with self.assertRaisesRegex(ValueError, "constraint 1 failed"):
            expand(p)
        p["variables"].update(bore=8, length=79)
        with self.assertRaisesRegex(ValueError, "constraint 2 failed"):
            expand(p)
        for constraints in (None, [["le", 0, 0]] * 33, [["lt", 0]], [["ne", 0, 1]],
                            [["lt", "abc", 1]], [["le", False, 1]], [[[], 2, 3]]):
            with self.subTest(constraints=constraints), self.assertRaises(ValueError):
                expand(dict(plate(), constraints=constraints))

    def test_unused_definitions_and_cycles(self):
        for expr in ("$missing", "$a", ["mul", "$b", 2], ["div", 1, 0]):
            p = plate()
            p["derived"].update(a=expr, b="$a")
            with self.subTest(expr=expr), self.assertRaises(ValueError):
                expand(p)

    def test_reject_bad_symbols(self):
        for name in ("pi", "r", "1", "", "x.y", "$a", "a" * 33, "宽", 0):
            p = plate()
            p["variables"][name] = 1
            with self.subTest(name=name), self.assertRaises(ValueError):
                expand(p)

    def test_reject_type_range_and_arity(self):
        for value in (True, False, None, 0, -1, math.nan, math.inf, -math.inf, 10**400,
                      "1+1", "$pi*2", ["div", 1, 0], ["div", 1, 1e-320],
                      ["mul", 10**17, 2, 0.01], ["add", 2], ["mul"] + [1] * 33,
                      ["sub", 3, 1, 1], ["abs", -1], {"value": 2}, [1, 2], []):
            with self.subTest(value=value), self.assertRaises(ValueError):
                expand(dict(plate(), expected_mm3=value))

    def test_reject_invalid_schema(self):
        for changes in (dict(extra=0), dict(variables={}), dict(variables={"a": True}),
                        dict(derived=[]), dict(steps=[]), dict(steps=plate()["steps"] * 17),
                        dict(steps=[{}, {}]), dict(steps=[{"op": []}, {}]),
                        dict(derived={"x%d" % i: 1 for i in range(64)})):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                expand(dict(plate(), **changes))
        for key, value in (("op", "$bore"), ("through", 1), ("top", False),
                           ("x", ["unknown", 1]), ("x", ["div", 1, 0])):
            p = plate()
            p["steps"][1][key] = value
            with self.subTest(key=key), self.assertRaises(ValueError):
                expand(p)

    def test_depth_and_work_limits(self):
        expr = 1
        for _ in range(25):
            expr = ["add", expr, 1]
        with self.assertRaises(ValueError):
            expand(dict(plate(), expected_mm3=expr))
        p = plate()
        p["steps"][0]["origin"] = [[1] * 64] * 64
        with self.assertRaisesRegex(ValueError, "too complex"):
            expand(p)

    def test_spatial_limits_still_checked(self):
        p = plate()
        p["variables"]["height"] = 100001
        with self.assertRaises(ValueError):
            shapes.recipe(dict(shape="compound", params=expand(p)))
