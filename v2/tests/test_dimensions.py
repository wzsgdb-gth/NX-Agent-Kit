"""Mock NX dimensions and persistent expression identities, no Journal or disk writes."""
import math
from types import SimpleNamespace as NS
import unittest
from unittest.mock import Mock

import solid_ops as ops
import workshop as w


class Features(list):
    def CreateCylinderBuilder(self, obj):
        if obj is not self[0]:
            raise AssertionError("wrong feature")
        self.builder.Destroy.reset_mock()
        return self.builder


class CylinderDimensions(unittest.TestCase):
    def setUp(self):
        self.feature = NS(Tag=17, FeatureType="CYLINDER", Suppressed=False,
                          GetAllChildren=lambda: (None,), GetParents=list,
                          GetFeatureWarningMessages=tuple, GetFeatureErrorMessages=tuple)
        self.body = NS(Tag=24, IsSolidBody=True, GetFeatures=lambda: [self.feature],
                       GetFaces=lambda: [NS(Tag=n) for n in (31, 32, 33)],
                       GetEdges=lambda: [NS(Tag=41), NS(Tag=42)])
        self.feature.GetBodies = lambda: [self.body]
        self.box = NS(Tag=11, IsSolidBody=True, GetFaces=list, GetEdges=list)
        self.box_volume = 120.0
        self.d = self.expression(201, "p3")
        self.h = self.expression(202, "p4")
        self.feature.GetExpressions = lambda: [self.h, None, self.d]
        self.features = Features([self.feature])
        self.builder = self.features.builder = NS(
            Type=0, ReverseDirection=False, BooleanOption=NS(Type=0),
            Origin=NS(X=30, Y=0, Z=0), Direction=NS(X=0, Y=0, Z=1),
            Diameter=self.d, Height=self.h, Destroy=Mock())
        self.part = NS(Tag=7, PartUnits="mm", Bodies=[self.box, self.body], Features=self.features)
        self.session = NS(Parts=NS(Work=self.part, Display=self.part),
                          UpdateManager=NS(DoUpdate=Mock(side_effect=self.regenerate)))
        self.uf = NS(ModlGeneral=NS(AskBoundingBox=self.bounds), Modeling=NS(AskMassProps3d=self.mass))
        self.nx = NS(BasePart=NS(Units=NS(Millimeters="mm")),
                     UF=NS(UFSession=NS(GetUFSession=lambda: self.uf)),
                     Features=NS(CylinderBuilder=NS(Types=NS(AxisDiameterAndHeight=0))),
                     GeometricUtilities=NS(BooleanOperation=NS(BooleanType=NS(Create=0))))
        self.size = (10.0, 10.0)
        self.noise = 0.0

    def expression(self, key, name):
        return NS(Tag=key, Name=name, Units=NS(Name="MilliMeter"), Value=10.0,
                  RightHandSide="10", IsNoEdit=False, IsNoUpdate=False,
                  IsInterpartExpression=False, IsMeasurementExpression=False,
                  IsRightHandSideLockedFromEdit=False,
                  GetOwningFeature=lambda: self.feature, GetUsingFeatures=lambda: [self.feature],
                  GetReferencingExpressions=lambda: (None,))

    def bounds(self, key):
        if key == self.box.Tag:
            return [0, 0, 0, 4, 5, 6]
        d, h = self.size
        return [30-d/2, -d/2, 0, 30+d/2, d/2, h]

    def mass(self, keys, *_):
        if keys == [self.box.Tag]:
            return [[1.48, self.box_volume/1000]]
        d, h = self.size
        return [[math.pi*d*(h+d/2)/100, (math.pi*d*d*h/4+self.noise)/1000]]

    def regenerate(self, mark):
        self.builder.Destroy.assert_called_once_with()
        self.assertEqual(mark, 99)
        self.d.Value = float(self.d.RightHandSide)
        self.h.Value = float(self.h.RightHandSide)
        self.size = (self.d.Value, self.h.Value)
        return 0

    def read(self):
        return w.dimensions(ops, self.nx, self.session, "17")

    def job(self, **values):
        return dict(op="workshop", kind="dimensions", snapshot=self.read()["snapshot"],
                    params=dict(target="17", values=values))

    def apply(self, job):
        w.update_dimensions(ops, self.nx, self.session, job, 99)

    def test_equal_dimensions_unordered_named_expressions(self):
        report = self.read()
        self.assertEqual(report["values"], {"d": 10, "h": 10})
        self.assertEqual(report["expressions"], {"d": "p3", "h": "p4"})
        self.assertEqual((report["feature"], report["body_id"]), ("17", "24"))
        self.assertRegex(report["snapshot"], "^[0-9a-f]{64}$")
        self.feature.GetExpressions = lambda: [self.d, self.h]
        self.noise = 1.2e-13
        self.assertEqual(self.read(), report)
        for values, expected in (({"d": 12}, (12, 10)), ({"h": 14}, (12, 14)),
                                 ({"d": 9.5, "h": 6.25}, (9.5, 6.25))):
            self.apply(self.job(**values))
            self.assertEqual(self.size, expected)
        self.assertEqual(self.session.UpdateManager.DoUpdate.call_count, 3)

    def test_inputs_and_noop(self):
        for values in ({}, {"p0": 3}, {"d": "12"}, {"h": 0}, {"d": True}, {"h": 1.0000001},
                       {"d": 1e6}, {"h": float("nan")}, {"d": 10}):
            with self.assertRaises(ValueError):
                self.apply(self.job(**values))
        self.assertEqual(self.d.RightHandSide, "10")
        self.session.UpdateManager.DoUpdate.assert_not_called()

    def test_inactive_or_unproven_dimensions(self):
        for obj, name, invalid in (
            (self.part, "PartUnits", "inch"), (self.feature, "FeatureType", "BLOCK"),
            (self.feature, "Suppressed", True), (self.builder, "Type", 1),
            (self.builder.BooleanOption, "Type", 2), (self.builder, "ReverseDirection", True),
            (self.d, "Units", NS(Name="Inch")), (self.d, "RightHandSide", "p0*2"),
            (self.d, "IsNoEdit", True), (self.d, "IsNoUpdate", True),
            (self.d, "IsInterpartExpression", True), (self.d, "IsMeasurementExpression", True),
            (self.d, "IsRightHandSideLockedFromEdit", True),
            (self.d, "GetOwningFeature", lambda: NS(Tag=444)),
            (self.d, "GetUsingFeatures", lambda: [self.feature, NS(Tag=445)]),
            (self.d, "GetReferencingExpressions", lambda: [self.h]),
            (self.builder, "Diameter", self.h), (self.h, "Name", "p3"),
            (self.feature, "GetAllChildren", lambda: [NS(Tag=91)]),
            (self.body, "GetFeatures", lambda: [self.feature, NS(Tag=92)]),
        ):
            with self.subTest(field=name):
                original = getattr(obj, name)
                setattr(obj, name, invalid)
                with self.assertRaises(ValueError):
                    self.read()
                setattr(obj, name, original)

    def test_builder_destroyed_on_rejection(self):
        self.builder.Diameter = NS(Tag=999, Name="p3")
        with self.assertRaises(ValueError):
            self.read()
        self.builder.Destroy.assert_called_once_with()

    def test_mapping_or_other_body_changed_before_execution(self):
        job = self.job(d=15)
        self.builder.Diameter, self.builder.Height = self.h, self.d
        with self.assertRaisesRegex(ValueError, "selection changed"):
            self.apply(job)
        self.builder.Diameter, self.builder.Height = self.d, self.h
        self.box_volume += 2
        with self.assertRaisesRegex(ValueError, "selection changed"):
            self.apply(job)
        self.session.UpdateManager.DoUpdate.assert_not_called()

    def test_other_solid_changed_during_update(self):
        def modify(mark):
            self.box_volume += 1
            return self.regenerate(mark)
        self.session.UpdateManager.DoUpdate.side_effect = modify
        with self.assertRaisesRegex(RuntimeError, "another solid"):
            self.apply(self.job(h=20))

    def test_expression_only_change_rejected(self):
        def stale(mark):
            self.regenerate(mark)
            self.size = (10.0, 10.0)
            return 0
        self.session.UpdateManager.DoUpdate.side_effect = stale
        with self.assertRaisesRegex(ValueError, "measured solid"):
            self.apply(self.job(h=20))

    def test_update_error_propagates_to_review_undo_scope(self):
        self.session.UpdateManager.DoUpdate.side_effect = lambda mark: 1
        with self.assertRaisesRegex(RuntimeError, "update returned errors"):
            self.apply(self.job(d=11))
