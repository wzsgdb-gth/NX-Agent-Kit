import ast
import math
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace as NS
from unittest import TestCase
from unittest.mock import Mock, patch

import solid_ops as ops
import task_journal as tj

BOX = {"origin": [0, 0, 0], "l": 100, "w": 60, "h": 20}
CYL = {"origin": [0, 0, 0], "dir": [0, 0, 2], "h": 20, "d": 8}
CONE = {"origin": [0, 0, 0], "dir": [1, 0, 0], "h": 30, "d1": 20, "d2": 10}
SPHERE = {"center": [1, 2, 3], "d": 6}


def body(key, v):
    item = Mock(Tag=key, IsSolidBody=True)
    item.vol = v
    item.GetFaces.return_value = [NS(Tag=key * 100)]
    item.GetEdges.return_value = [Mock(Tag=key * 100 + i) for i in (1, 2)]
    for edge in item.GetEdges():
        edge.GetVertices.return_value = [
            NS(X=0.0, Y=0.0, Z=0.0),
            NS(X=1.0, Y=0.0, Z=0.0),
        ]
    return item


class Solids(TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        home = patch.object(Path, "home", return_value=Path(tmp.name).resolve())
        home.start()
        self.addCleanup(home.stop)
        self.session = Mock()
        self.nx = Mock()
        self.part = self.session.Parts.Work
        self.part.Tag = self.session.Parts.Display.Tag = 78
        self.part.PartUnits = self.nx.BasePart.Units.Millimeters
        self.part.Bodies = [body(1, 120000)]
        self.uf = self.nx.UF.UFSession.GetUFSession.return_value
        self.uf.ModlGeneral.AskBoundingBox.return_value = [
            0.0,
            0.0,
            0.0,
            100.0,
            60.0,
            20.0,
        ]

        def mass(tags, *_):
            obj = next(b for b in self.part.Bodies if b.Tag == tags[0])
            return ([184.0, obj.vol / 1000], [])

        self.uf.Modeling.AskMassProps3d.side_effect = mass
        self.boolean = (
            self.part.Features.CreateBooleanBuilderUsingCollector.return_value
        )

    def stage(self, kind, params):
        snapshot = (
            None
            if kind in ops.SHAPES
            else ops.inspect(self.nx, self.session, "nx_measure")["snapshot"]
        )
        return tj.stage(
            {"op": "solid", "kind": kind, "params": params, "snapshot": snapshot}
        )["task_id"]

    def run_task(self, approve=lambda _: True):
        return tj.run(self.nx, self.session, approve)

    def test_syntax(self):
        ast.parse(Path(ops.__file__).read_text(encoding="utf8"), feature_version=(3, 7))

    def test_geometry(self):
        read = ops.inspect(self.nx, self.session, "nx_measure")
        self.assertEqual(read["bodies"][0]["volume_mm3"], 120000)
        self.assertEqual(read["bodies"][0]["area_mm2"], 18400)
        edges = ops.inspect(self.nx, self.session, "nx_list_edges:1")
        self.assertEqual(edges["edges"][1]["tag"], "102")
        self.assertEqual(edges["snapshot"], read["snapshot"])

    def test_bad_input(self):
        for kind, p in [
            ("cone", dict(CONE, d2=20)),
            ("cylinder", dict(CYL, dir=[0, 0, 0])),
            ("sphere", dict(SPHERE, d=-5)),
            ("box", dict(BOX, l=float("nan"))),
            ("boolean", {"target": "1", "tool": "1", "operation": "subtract"}),
            ("blend", {"target": "1", "size": 2, "indices": [1, 1]}),
        ]:
            with self.subTest(kind=kind), self.assertRaises(ValueError):
                self.stage(kind, p)
        self.assertFalse(tj.ticket().exists())

    def test_nx1872_integer_positions_use_doubles(self):
        for kind, params in (("box", BOX), ("sphere", SPHERE), ("cone", CONE), ("cylinder", CYL)):
            with self.subTest(kind=kind):
                ops.create(self.nx, self.part, kind, params)
                args = self.nx.Point3d.call_args.args
                self.assertEqual(list(args), params.get("origin", params.get("center")))
                self.assertTrue(all(type(c) is float for c in args))
        self.assertTrue(all(type(c) is float for c in ops.vector([0, 0, 0])))

    def test_primitives(self):
        for i, (k, p, builder, expected) in enumerate(
            [
                ("box", BOX, "BlockFeature", 120000),
                ("cylinder", CYL, "Cylinder", 320 * math.pi),
                ("cone", CONE, "Cone", 1750 * math.pi),
                ("sphere", SPHERE, "Sphere", 36 * math.pi),
            ],
            start=2,
        ):
            with self.subTest(k=k):
                b = getattr(
                    self.part.Features, "Create" + builder + "Builder"
                ).return_value
                b.CommitFeature.side_effect = lambda key=i, v=expected: (
                    self.part.Bodies.append(body(key, v))
                )
                key = self.stage(k, p)
                self.run_task()
                b.Destroy.assert_called_once()
                self.assertEqual(tj.task_status(key)["state"], "completed")
        self.part.Save.assert_not_called()

    def test_wrong_volume(self):
        b = self.part.Features.CreateSphereBuilder.return_value
        b.CommitFeature.side_effect = lambda: self.part.Bodies.append(body(2, 1))
        key = self.stage("sphere", SPHERE)
        with self.assertRaises(RuntimeError):
            self.run_task()
        self.session.UndoToMark.assert_called_once()
        self.assertEqual(tj.task_status(key)["state"], "failed")

    def test_stale_edges(self):
        self.stage("chamfer", {"target": "1", "indices": [0], "size": 2})
        self.part.Bodies[0].GetEdges().reverse()
        with self.assertRaises(ValueError):
            self.run_task()
        self.session.SetUndoMark.assert_not_called()

    def test_changed_after_review(self):
        self.stage("blend", {"target": "1", "indices": [0], "size": 2})

        def mutate(_):
            self.part.Bodies[0].vol = 9000
            return True

        with self.assertRaises(ValueError):
            self.run_task(mutate)
        self.session.SetUndoMark.assert_not_called()

    def test_edge_rows_and_snapshot_share_order(self):
        body1 = self.part.Bodies[0]
        edges = body1.GetEdges()
        expected = ops.inspect(self.nx, self.session, "nx_measure")["snapshot"]
        body1.GetEdges.side_effect = [edges, edges[::-1], edges[::-1]]
        result = ops.inspect(self.nx, self.session, "nx_list_edges:1")
        self.assertEqual(result["edges"][0]["tag"], "101")
        self.assertEqual(result["snapshot"], expected)

    def test_finish_reordered_edges(self):
        target = self.part.Bodies[0]
        stamp = ops.inspect(self.nx, self.session, "nx_measure")["snapshot"]
        target.GetEdges().reverse()
        with self.assertRaisesRegex(ValueError, "edge selection changed"):
            ops.finish(
                self.nx, self.part, target, "blend",
                {"target": "1", "indices": [0], "size": 2},
                self.uf, {"1": target}, stamp,
            )
        self.part.ScRuleFactory.CreateRuleEdgeDumb.assert_not_called()

    def test_blend_other_solid_changed(self):
        self.part.Bodies.append(body(2, 100))

        def mutate():
            self.part.Bodies[0].vol -= 10
            self.part.Bodies[1].GetEdges().reverse()

        builder = self.part.Features.CreateEdgeBlendBuilder.return_value
        builder.CommitFeature.side_effect = mutate
        self.stage("blend", {"target": "1", "indices": [0], "size": 2})
        with self.assertRaisesRegex(RuntimeError, "changed other solids"):
            self.run_task()
        self.session.UndoToMark.assert_called_once()
        builder.Destroy.assert_called_once()

    def test_edges(self):
        for kind, builder in (("chamfer", "Chamfer"), ("blend", "EdgeBlend")):
            b = getattr(self.part.Features, "Create" + builder + "Builder").return_value

            def trim():
                self.part.Bodies[0].vol -= 10

            b.CommitFeature.side_effect = trim
            self.stage(kind, {"target": "1", "indices": [0], "size": 2})
            self.run_task()
            b.Destroy.assert_called_once()
            self.part.ScRuleFactory.CreateRuleEdgeDumb.assert_called_with(
                [self.part.Bodies[0].GetEdges()[0]]
            )

    def test_booleans(self):
        for mode, result in (
            ("subtract", 119900),
            ("unite", 120100),
            ("intersect", 100),
        ):
            with self.subTest(mode=mode):
                self.part.Bodies = [body(1, 120000), body(2, 200)]
                self.boolean.CommitFeature.side_effect = lambda v=result: setattr(
                    self.part, "Bodies", [body(1, v)]
                )
                self.stage("boolean", {"target": "1", "tool": "2", "operation": mode})
                self.run_task()
                self.assertEqual(
                    self.boolean.Operation,
                    getattr(self.nx.Features.Feature.BooleanType, mode.capitalize()),
                )

    def test_many_tools_in_one_feature(self):
        self.part.Bodies.extend([body(2, 200), body(3, 250), body(4, 600)])
        keep = self.part.Bodies[3]
        self.boolean.CommitFeature.side_effect = lambda: setattr(
            self.part, "Bodies", [body(1, 120200), keep])
        self.stage("unite_many", dict(target="1", tools=["2", "3"]))
        self.assertTrue(self.run_task())
        self.assertEqual(self.boolean.Tools.Add.call_count, 2)
        self.boolean.CommitFeature.assert_called_once()
        self.boolean.Destroy.assert_called_once()

    def test_remaining_union_tool_rolls_back(self):
        self.part.Bodies.extend([body(2, 200), body(3, 250)])
        self.boolean.CommitFeature.side_effect = lambda: self.part.Bodies.pop()
        self.stage("unite_many", dict(target="1", tools=["2", "3"]))
        with self.assertRaises(RuntimeError):
            self.run_task()
        self.session.UndoToMark.assert_called_once()

    def test_bad_union_selection(self):
        for tools in (["1", "3"], ["2", "2"], ["2"], [1, "2"], ["2"]*16):
            with self.subTest(tools=tools), self.assertRaises(ValueError):
                self.stage("unite_many", dict(target="1", tools=tools))
        self.stage("unite_many", dict(target="1", tools=["2", "3"]))
        with self.assertRaisesRegex(ValueError, "missing union tool"):
            self.run_task()
        self.boolean.CommitFeature.assert_not_called()

    def test_no_cut(self):
        self.part.Bodies.append(body(2, 200))
        self.boolean.CommitFeature.side_effect = lambda: self.part.Bodies.pop()
        self.stage("boolean", {"target": "1", "tool": "2", "operation": "subtract"})
        with self.assertRaises(RuntimeError):
            self.run_task()
        self.session.UndoToMark.assert_called_once()

    def test_hole(self):
        cylinder = self.part.Features.CreateCylinderBuilder.return_value
        cylinder.CommitFeature.side_effect = lambda: self.part.Bodies.append(
            body(2, 320 * math.pi)
        )
        self.boolean.CommitFeature.side_effect = lambda: setattr(
            self.part, "Bodies", [body(1, 120000 - 320 * math.pi)]
        )
        self.stage(
            "hole", {"target": "1", "x": 12, "y": 12, "d": 8, "depth": 20, "offset": 0}
        )
        self.run_task()
        self.nx.Point3d.assert_called_with(12, 12, 20)
        self.nx.Vector3d.assert_called_with(0, 0, -1)
        self.boolean.Destroy.assert_called_once()

    def test_cancel(self):
        self.stage("sphere", SPHERE)
        self.assertFalse(self.run_task(lambda _: False))
        self.session.SetUndoMark.assert_not_called()

    def test_linear(self):
        p = {"target": "1", "axis": "Y", "count": 4, "spacing": 5, "reverse": True}
        self.assertEqual(ops.offsets(p), [-5, -10, -15])
        b = self.part.BaseFeatures.CreateMoveObjectBuilder.return_value
        b.Commit.side_effect = lambda: self.part.Bodies.append(
            body(len(self.part.Bodies) + 1, 120000)
        )
        self.stage("linear", p)
        self.run_task()
        self.assertEqual(b.Destroy.call_count, 3)
        self.assertEqual(b.TransformMotion.DeltaY, -15)

    def test_circular(self):
        p = {
            "target": "1",
            "axis": "Z",
            "center": [0, 0, 0],
            "count": 4,
            "angle": 360,
            "reverse": False,
        }
        self.assertEqual(ops.offsets(p), [90, 180, 270])
        self.assertEqual(ops.offsets(dict(p, angle=180)), [60, 120, 180])
        b = self.part.BaseFeatures.CreateMoveObjectBuilder.return_value
        b.Commit.side_effect = lambda: self.part.Bodies.append(
            body(len(self.part.Bodies) + 1, 120000)
        )
        self.stage("circular", p)
        self.run_task()
        self.assertEqual(b.TransformMotion.Angle.RightHandSide, "270")
        self.assertTrue(all(type(c) is float for c in self.nx.Point3d.call_args.args))

    def test_mirror(self):
        self.stage("mirror", {"target": "1", "plane": "YZ", "shift": -10.0})
        b = self.part.Features.CreateDatumPlaneBuilder.return_value
        b.Commit.return_value.GetEntities.return_value = [NS(Tag=41)]
        self.uf.Modeling.CreateMirrorBody.side_effect = lambda *_: (
            self.part.Bodies.append(body(2, 120000))
        )
        self.run_task()
        self.uf.Modeling.CreateMirrorBody.assert_called_once_with(1, 41)
        b.Destroy.assert_called_once()

    def test_partial_pattern(self):
        self.stage(
            "linear",
            {"target": "1", "axis": "X", "count": 4, "spacing": 10, "reverse": False},
        )
        with self.assertRaises(RuntimeError):
            self.run_task()
        self.session.UndoToMark.assert_called_once()

    def test_revolve(self):
        self.part.Bodies = []
        points = [{"x": x, "y": y} for x, y in [(0, 2), (10, 2), (10, 4), (0, 4)]]
        job = {
            "op": "revolve",
            "lines": [[points[i], points[(i + 1) % 4]] for i in range(4)],
            "circles": [],
            "angle": 180.0,
            "axis_start": {"x": 0, "y": 0},
            "axis_end": {"x": 10, "y": 0},
            "reverse": True,
        }
        with self.assertRaises(ValueError):
            tj.validate(
                dict(job, axis_start={"x": 0, "y": 3}, axis_end={"x": 10, "y": 3})
            )
        expected = 60 * math.pi
        self.assertAlmostEqual(tj.revolution(job)[2], expected)
        self.uf.Modl.CreateRevolved.side_effect = lambda *_: self.part.Bodies.append(
            body(2, expected)
        )
        tj.stage(job)
        self.run_task()
        self.assertEqual(
            self.uf.Modl.CreateRevolved.call_args.args[3], [-1.0, 0.0, 0.0]
        )

    def test_journal_to_local_bridge(self):
        import sys
        import threading
        import time
        from types import ModuleType

        import channel
        import nxak2_journal

        nx = ModuleType("NXOpen")
        nx.UF = ModuleType("NXOpen.UF")
        nx.UF.UFSession = self.nx.UF.UFSession
        nx.Session = NS(GetSession=lambda: self.session)
        nx.BasePart = self.nx.BasePart
        self.part.Features = []
        live = channel.state_path("default")
        with patch.dict(sys.modules, {"NXOpen": nx, "NXOpen.UF": nx.UF}):
            worker = threading.Thread(target=nxak2_journal.main, daemon=True)
            worker.start()
            for _ in range(120):
                if live.exists() and live.stat().st_size:
                    break
                time.sleep(0.01)
            try:
                self.part.Notes = [Mock(Tag=11)]
                self.part.Notes[0].GetText.return_value = ["HELLO"]
                self.assertEqual(
                    channel.query(live, "nx_list_annotations")["result"]["notes"][0][
                        "text"
                    ],
                    "HELLO",
                )
                self.uf.Modeling.AskMinimumDist.return_value = (
                    2.0,
                    [0.0, 0.0, 0.0],
                    [2.0, 0.0, 0.0],
                )
                distance = channel.query(
                    live, 'query:{"op":"edges","a":"1","indices":[0,1]}'
                )
                self.assertEqual(distance["result"]["distance_mm"], 2)
                self.assertIn("error", channel.query(live, 'query:{"op":"save"}'))
                self.assertFalse(
                    channel.query(live, "nx_live_capabilities")["result"][
                        "execution_verified"
                    ]
                )
                self.assertIn("error", channel.query(live, "nx_set_attribute"))
                rows = channel.query(live, "nx_measure")["result"]
                self.assertEqual(rows["bodies"][0]["volume_mm3"], 120000)
                edges = channel.query(live, "nx_list_edges:1")["result"]
                self.assertEqual(rows["snapshot"], edges["snapshot"])
                self.part.Dimensions = [NS(Tag=99, ComputedSize=12.0, Name="test_dim")]
                self.assertEqual(
                    channel.query(live, "nx_list_dimensions")["result"]["dimensions"][
                        0
                    ]["value"],
                    12.0,
                )
                for method in (
                    "nx_set_param",
                    "nx_create_dimension",
                    "nx_import",
                    "nx_list_edges:1:bad",
                    "nx_chamfer",
                    "nx_hole",
                    "nx_boolean",
                    "nx_box",
                ):
                    self.assertIn("error", channel.query(live, method))
            finally:
                if live.exists():
                    channel.query(live, "nx_part_info")
                worker.join(2)
            self.assertFalse(worker.is_alive())
            self.session.SetUndoMark.assert_not_called()

    def test_invalid_measurement(self):
        self.uf.Modeling.AskMassProps3d.return_value = ([0.0, 0.0], [])
        self.uf.Modeling.AskMassProps3d.side_effect = None
        with self.assertRaises(ValueError):
            ops.inspect(self.nx, self.session, "nx_measure")

    def test_only_metric(self):
        self.part.PartUnits = "inch"
        with self.assertRaises(ValueError):
            ops.inspect(self.nx, self.session, "nx_measure")
        self.stage("box", BOX)
        with self.assertRaises(ValueError):
            self.run_task()
        self.session.SetUndoMark.assert_not_called()
