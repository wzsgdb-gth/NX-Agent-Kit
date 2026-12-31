"""Fixed datums, design checks and actual native builder arguments."""

import ast
import math
from pathlib import Path
from types import SimpleNamespace as NS
from unittest import TestCase
from unittest.mock import Mock, patch

import bearing703 as bearing


BASE = dict(length=120, width=60, foot=12, span=64, web=32, boss=54, bore=32, bolt=10)
CHANGED = dict(BASE, length=128, foot=14, web=36, bore=36, bolt=12)


class Bearing(TestCase):
    def test_plan(self):
        ast.parse(Path(bearing.__file__).read_bytes(), feature_version=(3, 7))
        for sample, target in [(BASE, 202825.89504896442), (CHANGED, 224722.4627459303)]:
            job, cuts, volume = bearing.compile_plan(sample)
            self.assertEqual(job, dict(op="native_bearing", params=sample))
            self.assertIsNot(job["params"], sample)
            self.assertEqual(cuts, [])
            self.assertAlmostEqual(volume, target)

    def test_rejected_before_modelling(self):
        for change in (dict(length=114), dict(width=54), dict(bolt=18), dict(bolt=True),
                       dict(web=40), dict(web=4), dict(span=74), dict(span=60),
                       dict(foot=16), dict(foot=5), dict(foot=0), dict(boss=61),
                       dict(bore=49), dict(bore=float("nan")), dict(bore=10**300),
                       dict(width="nxak_foot+10"), dict(collar=5), dict(length=math.inf)):
            with self.subTest(change=change), self.assertRaises(ValueError):
                bearing.compile_plan(dict(BASE, **change))
        plan, _, expected = bearing.compile_plan(BASE)
        with self.assertRaises(ValueError):
            bearing.execute(None, None, plan, expected + 1)

    def test_derived_expressions(self):
        rows = {"nxak_" + k: {"mm": v} for k, v in CHANGED.items()}
        rows.update(nxak_height={"mm": 78, "formula": "nxak_foot + nxak_span"},
                    nxak_reach={"mm": 46, "formula": "nxak_web + 10"})
        self.assertEqual(bearing.checked_expressions("native_bearing", CHANGED, rows), rows)
        for bad in (dict(nxak_reach={"mm": 46, "formula": "46"}),
                    dict(nxak_height={"mm": 76, "formula": "nxak_foot+nxak_span"}),
                    dict(nxak_length={"mm": 120}), dict(p0={"mm": 30}), dict(nxak_bore=None)):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                bearing.checked_expressions("native_bearing", CHANGED, dict(rows, **bad))

    def build(self, params, bounds):
        plan, _, expected = bearing.compile_plan(params)
        nx = Mock()
        nx.BasePart.Units.Millimeters = "mm"
        nx.Point3d.side_effect = nx.Vector3d.side_effect = lambda *args: args
        nx.Features.Feature.Null = nx.Features.Cylinder.Null = None
        part = Mock(Tag=1, PartUnits="mm", Bodies=[])
        session = NS(Parts=NS(Work=part, Display=part))
        api = bearing._native()
        ops = api._operations()
        expressions, builders, sequence = {}, [], []

        def create_expression(text, unit):
            self.assertIs(unit, part.UnitCollection.GetBase.return_value)
            key, rhs = text.split("=")
            value = sum(expressions[x]["mm"] if x in expressions else float(x)
                        for x in rhs.split("+"))
            expressions[key] = {"mm": value}
            if "+" in rhs:
                expressions[key]["formula"] = rhs
            return NS(Name=key, Value=value)

        def factory(null):
            self.assertIsNone(null)
            b = Mock()
            builders.append(b)
            body = NS(Tag=len(builders), IsSolidBody=True)
            b.CommitFeature.side_effect = lambda: part.Bodies.insert(0, body)
            return b

        def combine(nx, work, a, b, op):
            self.assertIs(work, part)
            self.assertEqual((a.Tag, b.Tag), (1, len(builders)))
            part.Bodies.remove(b)
            sequence.append(op)

        part.Expressions.CreateWithUnits.side_effect = create_expression
        part.Features.CreateBlockFeatureBuilder.side_effect = factory
        part.Features.CreateCylinderBuilder.side_effect = factory
        ops.combine = combine
        ops.measure = Mock(return_value=dict(volume_mm3=expected, bounds_mm=bounds))
        with patch.object(api, "_operations", return_value=ops), patch.object(
                bearing, "_native", return_value=api):
            self.assertEqual(bearing.execute(nx, session, plan, expected), expected)
        bearing.checked_expressions("native_bearing", params, expressions)
        self.assertEqual(sequence, ["unite"] * 2 + ["subtract"] * 5)
        for b in builders:
            b.Destroy.assert_called_once_with()
        return builders

    def test_association_and_fixed_datums(self):
        for params in (BASE, CHANGED):
            base, upright, boss, bore, *mounts = self.build(
                params, [0, 0, 0, params["length"], 60, params["foot"] + 64])
            base.SetOriginAndLengths.assert_called_once_with(
                (0, 0, 0), "nxak_length", "nxak_width", "nxak_foot")
            upright.SetOriginAndLengths.assert_called_once_with(
                (28, 14, 0), "nxak_span", "nxak_web", "nxak_height")
            for b, diameter in ((boss, "nxak_boss"), (bore, "nxak_bore")):
                self.assertEqual((b.Origin, b.Direction), ((60, 9, 44), (0, 1, 0)))
                self.assertEqual((b.Diameter.RightHandSide, b.Height.RightHandSide),
                                 (diameter, "nxak_reach"))
            self.assertEqual([b.Origin for b in mounts],
                             [(12, 12, 0), (12, 48, 0), (108, 12, 0), (108, 48, 0)])
            for b in mounts:
                self.assertEqual(b.Direction, (0, 0, 1))
                self.assertEqual((b.Diameter.RightHandSide, b.Height.RightHandSide),
                                 ("nxak_bolt", "nxak_foot"))

    def test_wrong_bounds_rejected(self):
        with self.assertRaisesRegex(RuntimeError, "unexpected bearing geometry"):
            self.build(CHANGED, [0, 0, 0, 120, 60, 76])
