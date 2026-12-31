"""No NX binaries needed for expression links, sketch solver and builder checks."""
import ast
from pathlib import Path
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock, patch

import sketch703 as sketch


DIMS = dict(length=80, width=50, height=12)


class NativeSketch(TestCase):
    def test_plan(self):
        ast.parse(Path(sketch.__file__).read_bytes(), feature_version=(3, 7))
        p, cuts, v = sketch.compile_plan(DIMS)
        self.assertEqual(p, {"op": "native_sketch", "params": DIMS})
        self.assertIsNot(p["params"], DIMS)
        self.assertEqual((cuts, v), ([], 48000))
        self.assertEqual(sketch.compile_plan(dict(length=100, width=60, height=15))[2], 90000)

    def test_invalid(self):
        for p in [None, {}, dict(DIMS, path="a")] + [
                dict(DIMS, width=x) for x in (True, "50", 0, .099, float("inf"), float("nan"), 100001)]:
            with self.subTest(p=p), self.assertRaises(ValueError):
                sketch.compile_plan(p)

    def setUp(self):
        self.nx = Mock()
        self.nx.Point3d.side_effect = lambda *p: p
        self.nx.Sketch.ConstraintGeometry.side_effect = SimpleNamespace
        self.nx.Sketch.DimensionGeometry.side_effect = SimpleNamespace
        self.part = Mock()
        self.part.PartUnits = self.nx.BasePart.Units.Millimeters
        self.part.Sketches = Mock()
        self.part.Sketches.__iter__ = Mock(return_value=iter(()))
        self.part.Curves.CreateLine.side_effect = lambda a, b: (a, b)
        self.sk = self.part.Sketches.CreateNewSketchInPlaceBuilder.return_value.Commit.return_value
        self.sk.GetStatus.return_value = (self.nx.Sketch.Status.WellConstrained, 0)
        self.part.Bodies = []
        self.driver = self.part.Features.CreateExtrudeBuilder.return_value
        self.driver.CommitFeature.side_effect = lambda: self.part.Bodies.append(Mock(IsSolidBody=True))
        self.session = Mock()
        self.session.Parts.Work = self.session.Parts.Display = self.part
        self.ops = Mock()
        self.ops.length.side_effect = str
        self.ops.measure.return_value = dict(volume_mm3=48000, bounds_mm=[0, 0, 0, 80, 50, 12])
        self.inputs = {}
        self.part.Expressions.CreateWithUnits.side_effect = self.expression

    def expression(self, text, unit):
        self.assertIs(unit, self.part.UnitCollection.GetBase.return_value)
        name, value = text.split("=")
        self.inputs[name] = SimpleNamespace(Name=name, Value=float(value))
        return self.inputs[name]

    def build(self):
        plan, _, expected = sketch.compile_plan(DIMS)
        with patch.object(sketch, "_operations", return_value=self.ops):
            return sketch.execute(self.nx, self.session, plan, expected)

    def test_links(self):
        self.assertEqual(self.build(), 48000)
        self.assertEqual(self.sk.CreateCoincidentConstraint.call_count, 4)
        self.assertEqual(self.sk.CreateFixedConstraint.call_count, 1)
        self.assertEqual(self.sk.CreateHorizontalConstraint.call_count, 2)
        self.assertEqual(self.sk.CreateVerticalConstraint.call_count, 2)
        self.assertEqual(self.sk.CreateDimension.call_count, 2)
        for call, key in zip(self.sk.CreateDimension.call_args_list, ("nxak_length", "nxak_width")):
            self.assertIs(call.args[4], self.inputs[key])
            self.assertIs(call.args[5], self.nx.Sketch.DimensionOption.CreateAsDriving)
        self.assertEqual(self.driver.Limits.EndExtend.Value.RightHandSide, "nxak_height")
        self.driver.Destroy.assert_called_once()
        self.sk.Deactivate.assert_called_once()

    def test_undersolved_sketch(self):
        self.sk.GetStatus.return_value = (self.nx.Sketch.Status.UnderConstrained, 1)
        with self.assertRaises(RuntimeError):
            self.build()
        self.sk.Deactivate.assert_called_once()
        self.driver.CommitFeature.assert_not_called()

    def test_deferred_solve_requires_explicit_confirmation(self):
        S = self.nx.Sketch.Status
        self.sk.GetStatus.side_effect = [(S.NotEvaluated, 0), (S.WellConstrained, 0)]
        self.assertEqual(self.build(), 48000)
        self.sk.CalculateStatus.assert_called_once()
        self.assertEqual(self.sk.GetStatus.call_count, 2)

    def test_unconfirmed_zero_free_is_not_success(self):
        self.sk.GetStatus.return_value = (self.nx.Sketch.Status.NotEvaluated, 0)
        with self.assertRaises(RuntimeError):
            self.build()
        self.sk.CalculateStatus.assert_called_once()
        self.driver.CommitFeature.assert_not_called()

    def test_wrong_bounds(self):
        self.ops.measure.return_value["bounds_mm"][0] = 2
        with self.assertRaises(RuntimeError):
            self.build()
