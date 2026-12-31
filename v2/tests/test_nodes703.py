"""Node-based plate validation and feature construction contracts."""
import ast
import math
from pathlib import Path
from unittest import TestCase
from unittest.mock import Mock

import nodes703 as nodes


DIMS = dict(length=120, width=64, height=10, pitch=40, margin=12, d=8)


class PlateNodes(TestCase):
    def test_plan(self):
        ast.parse(Path(nodes.__file__).read_bytes(), feature_version=(3, 7))
        job, cuts, volume = nodes.compile_plan(DIMS)
        self.assertEqual(job, dict(op="native_nodes", params=DIMS))
        self.assertIsNot(job["params"], DIMS)
        self.assertEqual(cuts, [])
        self.assertAlmostEqual(volume, 76800 - 960 * math.pi)
        with self.assertRaises(ValueError):
            nodes.compile_plan(dict(DIMS, pitch=56))

    def test_center_formula_and_readback(self):
        rows = {"nxak_" + k: dict(mm=v) for k, v in DIMS.items()}
        rows.update(nxak_mid=dict(mm=60, formula="nxak_length/2"),
                    nxak_back=dict(mm=52, formula="nxak_width-nxak_margin"),
                    nxak_left=dict(mm=20, formula="nxak_mid-nxak_pitch"),
                    nxak_right=dict(mm=100, formula="nxak_mid+nxak_pitch"),
                    nxak_ycenter=dict(mm=32, formula="nxak_width / 2"))
        self.assertEqual(nodes.checked_expressions("native_nodes", DIMS, rows), rows)
        for bad in (dict(mm=32, formula="32"), dict(mm=31, formula="nxak_width/2"),
                    dict(mm=32), None):
            with self.assertRaises(ValueError):
                nodes.checked_expressions("native_nodes", DIMS, dict(rows, nxak_ycenter=bad))

    def test_mirror_associative_plane(self):
        nx, part, seed, update = Mock(), Mock(), Mock(), Mock()
        builder = part.Features.CreateMirrorFeatureBuilder.return_value
        nodes._mirror(nx, part, seed, 64, update)
        builder.FeatureSet.Add.assert_called_once_with(seed)
        expression = part.Expressions.CreateWithUnits
        expression.assert_called_once_with("nxak_ycenter=nxak_width/2",
                                           part.UnitCollection.GetBase.return_value)
        part.Scalars.CreateScalarExpression.assert_called_once_with(
            expression.return_value, nx.Scalar.DimensionalityType.Length, update)
        self.assertIs(builder.PlaneConstructor, part.Planes.CreatePlane.return_value)
        builder.PlaneConstructor.SetGeometry.assert_called_once_with(
            [part.Points.CreatePoint.return_value, part.Directions.CreateDirection.return_value])
        builder.CommitFeature.assert_called_once()
        builder.Destroy.assert_called_once()

    def test_linear_parent_set_and_pitch(self):
        nx, gu, part, update = Mock(), Mock(), Mock(), Mock()
        seeds = [Mock(), Mock()]
        nodes._array(nx, gu, part, seeds, update)
        builder = part.Features.CreatePatternFeatureBuilder.return_value
        builder.FeatureList.Add.assert_called_once_with(seeds)
        self.assertIs(builder.PatternService.PatternType, gu.PatternDefinition.PatternEnum.Linear)
        spacing = builder.PatternService.RectangularDefinition.XSpacing
        spacing.NCopies.SetFormula.assert_called_once_with("2")
        spacing.PitchDistance.SetFormula.assert_called_once_with("2*nxak_pitch")
        builder.CommitFeature.assert_called_once()
        builder.Destroy.assert_called_once()

    def test_rejected_nodes_destroyed_without_commit(self):
        nx, part = Mock(), Mock()
        for builder, call in (
                (part.Features.CreateMirrorFeatureBuilder.return_value,
                 lambda: nodes._mirror(nx, part, Mock(), 64, Mock())),
                (part.Features.CreatePatternFeatureBuilder.return_value,
                 lambda: nodes._array(nx, Mock(), part, [Mock(), Mock()], Mock()))):
            builder.Validate.return_value = False
            with self.assertRaises(RuntimeError):
                call()
            builder.Destroy.assert_called_once()
            builder.CommitFeature.assert_not_called()
