"""Offline coverage for bounded multi-operation plans and measurement gates."""

import ast
import math
from pathlib import Path
from types import SimpleNamespace as NS
from unittest import TestCase
from unittest.mock import Mock, patch

import background_shapes as shapes
import compound69 as compound


BOX = dict(op="box", l=40, w=30, h=10)
THROUGH = dict(op="hole", x=8, y=8, d=4, top=10, depth=10, through=True)
EDGE = dict(op="chamfer", edges=[[0, 0, 0, 0, 0, 10]], size=1)
GRID = dict(THROUGH, op="grid", rows=2, cols=2, pitch_x=10, pitch_y=10)
CIRCLE = dict(THROUGH, op="circle", radius=8, x=20, y=15, count=4)


def request(*steps, expected=9000):
    return dict(shape="compound", params=dict(steps=list(steps), expected_mm3=expected))


class Plan(TestCase):
    def test_embedded_python(self):
        ast.parse(Path(compound.__file__).read_bytes(), feature_version=(3, 7))

    def test_primitives_and_modes(self):
        steps = [
            BOX, dict(op="cylinder", mode="unite", d=10, h=5, origin=[10, 10, 10]),
            dict(op="sphere", mode="subtract", d=2, center=[5, 5, 10]),
            dict(op="cone", mode="intersect", d1=20, d2=5, h=15),
        ]
        data = request(*steps)
        digest = shapes.digest(data)
        plan, cuts, expected = shapes.recipe(data)
        self.assertFalse(cuts)
        self.assertEqual(expected, 9000)
        self.assertEqual(shapes.digest(data), digest)
        self.assertEqual(plan["steps"][0]["params"]["origin"], [0, 0, 0])
        self.assertEqual(plan["steps"][1]["params"]["dir"], [0, 0, 1])
        self.assertAlmostEqual(plan["steps"][2]["volume"], 4 * math.pi / 3)

    def test_profiles(self):
        rect = [[0, 2], [10, 2], [10, 4], [0, 4]]
        for shape, expected in [
            (dict(op="extrude", vertices=rect, distance=8), 160),
            (dict(op="revolve", vertices=rect, axis_start=[0, 0], axis_end=[1, 0],
                  angle=360), math.pi * 120),
        ]:
            job, _, _ = shapes.recipe(request(shape, EDGE))
            self.assertAlmostEqual(job["steps"][0]["volume"], expected)
            with self.assertRaises(ValueError):
                shapes.recipe(request(BOX, dict(shape, mode="unite")))

    def test_array_expansion(self):
        job, _, _ = shapes.recipe(request(BOX, GRID, dict(CIRCLE, start_deg=90)))
        points = [s["params"]["origin"][:2] for s in job["steps"][1:]]
        self.assertEqual(points[:4], [[8, 8], [18, 8], [8, 18], [18, 18]])
        for actual, expected in zip(points[4:], [[20, 23], [12, 15], [20, 7], [28, 15]]):
            for x, y in zip(actual, expected):
                self.assertAlmostEqual(x, y)

    def test_bad_requests(self):
        invalid = [
            request(), request(BOX), request(*([BOX] + [THROUGH] * 32)),
            request(BOX, *([GRID] * 9)), request(dict(BOX, mode=None), THROUGH),
            request(THROUGH, BOX), request(BOX, BOX), request(BOX, dict(BOX, mode="save")),
            request(BOX, dict(BOX, mode="unite", path="a.prt")),
            request(BOX, dict(BOX, mode="unite", l=True)),
            request(BOX, dict(THROUGH, through=1)), request(BOX, dict(THROUGH, depth=0)),
            request(BOX, dict(GRID, cols=True)), request(BOX, dict(GRID, pitch_x=4)),
            request(BOX, dict(GRID, rows=1)), request(BOX, dict(CIRCLE, radius=1)),
            request(BOX, dict(CIRCLE, count=0)), request(BOX, dict(CIRCLE, start_deg=361)),
            request(BOX, dict(THROUGH, y=100000)), request(BOX, dict(EDGE, size=-1)),
            request(BOX, dict(EDGE, edges=EDGE["edges"] * 2)),
            request(BOX, dict(EDGE, edges=[[0, 0, 1, 0, 0, 0]])),
            request(BOX, dict(EDGE, edges=[[0, 0, 1, 0, 0, 1]])),
            request(BOX, dict(EDGE, edge_id=1)), request(BOX, dict(op="script", data="")),
            request(BOX, EDGE, expected=True), request(BOX, EDGE, expected=float("nan")),
            request(BOX, EDGE, expected=0), request(BOX, dict(EDGE, notes="x" * 32768)),
        ]
        for data in invalid:
            with self.subTest(data=str(data)[:150]), self.assertRaises((ValueError, TypeError)):
                shapes.recipe(data)


class Worker(TestCase):
    def setUp(self):
        self.nx = Mock()
        self.uf = self.nx.UF.UFSession.GetUFSession.return_value
        self.part = NS(Tag=999, Bodies=[], PartUnits=self.nx.BasePart.Units.Millimeters)
        self.session = NS(Parts=NS(Work=self.part, Display=self.part))
        self.built = 0
        self.cuts = []
        for name in ("create", "combine", "measure", "finish_edges"):
            self.enterContext(patch.object(shapes.ops, name, getattr(self, name)))

    def create(self, nx, part, kind, p):
        self.built += 1
        part.Bodies.append(NS(Tag=self.built, IsSolidBody=True, volume=shapes.ops.volume(kind, p),
                              area=3800., faces=6, GetEdges=lambda: [NS(
                                  Tag=self.built * 10, SolidEdgeType=nx.Edge.EdgeType.Linear)]))

    def measure(self, uf, body):
        return dict(volume_mm3=body.volume, area_mm2=body.area, face_count=body.faces)

    def combine(self, nx, part, old, tool, mode):
        self.cuts.append(mode)
        part.Bodies.remove(tool)
        if mode == "subtract":
            old.volume -= tool.volume
            old.area += math.pi * 4 * 8
            old.faces += 1
        elif mode == "intersect":
            old.volume = min(old.volume, tool.volume) / 2
        else:
            old.volume += tool.volume

    def finish_edges(self, nx, part, edges, name, size):
        self.cuts.append((name, len(edges)))
        part.Bodies[0].volume -= 5
        part.Bodies[0].faces += 1

    def run_plan(self, *steps, **kwargs):
        return shapes.execute(self.nx, self.session, request(*steps, **kwargs))

    def test_array_measured_each_time(self):
        v = 12000 - 160 * math.pi
        self.assertAlmostEqual(self.run_plan(BOX, GRID, expected=v), v)
        self.assertEqual(self.cuts, ["subtract"] * 4)

    def test_wrong_hole_end_stops_at_first_mismatch(self):
        with self.assertRaises(RuntimeError) as error:
            self.run_plan(BOX, dict(THROUGH, through=False), GRID)
        self.assertEqual(error.exception.step_index, 2)
        self.assertIn("hole", str(error.exception.__cause__))
        self.assertEqual(self.built, 2)

    def test_blind_hole_delta(self):
        case = dict(op="hole", params={"d": 4, "h": 3}, through=False)
        before = dict(volume_mm3=12000, area_mm2=3800, face_count=6)
        after = dict(volume_mm3=12000 - 12*math.pi, area_mm2=3800 + 12*math.pi, face_count=8)
        compound._verify_change(case, before, after, 12*math.pi)
        for changed in (dict(area_mm2=3800), dict(face_count=7), dict(volume_mm3=11000)):
            with self.assertRaises(RuntimeError):
                compound._verify_change(case, before, dict(after, **changed), 12*math.pi)

    def test_boolean_and_finish(self):
        self.uf.ModlGeneral.AskBoundingBox.return_value = EDGE["edges"][0]
        actual = self.run_plan(BOX, dict(BOX, mode="unite", origin=[0, 0, 10]),
                               dict(BOX, mode="intersect"), EDGE,
                               dict(EDGE, op="fillet"), expected=5990)
        self.assertEqual(actual, 5990)
        self.assertEqual(self.cuts, ["unite", "intersect", ("chamfer", 1), ("blend", 1)])
        self.assertEqual(self.uf.ModlGeneral.AskBoundingBox.call_count, 2)

    def test_wrong_expected_volume(self):
        with self.assertRaises(RuntimeError) as error:
            self.run_plan(BOX, GRID, expected=12000)
        self.assertEqual(error.exception.step_index, 5)

    def test_ambiguous_edge(self):
        self.uf.ModlGeneral.AskBoundingBox.return_value = EDGE["edges"][0]
        edges = [NS(Tag=i, SolidEdgeType=self.nx.Edge.EdgeType.Linear) for i in (11, 12)]
        with self.assertRaises(ValueError):
            compound._edge_objects(self.nx, self.uf, NS(GetEdges=lambda: edges), EDGE["edges"])

    def test_only_new_metric_part(self):
        self.create(self.nx, self.part, "box", dict(BOX, origin=[0, 0, 0]))
        with self.assertRaises(RuntimeError):
            self.run_plan(BOX, THROUGH)
        self.assertEqual(self.built, 1)

    def test_tool_must_be_consumed(self):
        with patch.object(shapes.ops, "combine", lambda *args: None):
            with self.assertRaises(RuntimeError) as error:
                self.run_plan(BOX, THROUGH)
            self.assertEqual(error.exception.step_index, 2)
