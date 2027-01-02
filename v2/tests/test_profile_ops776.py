# SPDX-License-Identifier: LicenseRef-NXAK-Personal-1.1
"""Offline fixtures for profile holes. No NX process is used here."""
import math
from types import SimpleNamespace as NS
from unittest import TestCase
from unittest.mock import Mock, patch

import profile_ops776 as holes


def spec(**changes):
    return dict(dict(origin=[20, 10, 20], axis=[0, 0, -2], diameter=6, depth=10,
                     through=False), **changes)


def fixture():
    entry = NS(Tag=1)
    bottom = NS(Tag=2)
    edges = [NS(Tag=k, SolidEdgeType=4, GetLength=lambda: math.pi*6) for k in (3, 4)]
    wall = NS(Tag=5, GetEdges=lambda: edges)
    body = NS(Tag=6, IsSolidBody=True, GetFaces=lambda: [entry])
    feature = NS(Tag=7, FeatureType="SIMPLE HOLE", Suppressed=False,
                 GetFaces=lambda: [wall, bottom],
                 GetExpressions=lambda: [NS(Name=k, Value=v) for k, v in
                                         (("a", 6), ("b", 10), ("c", 0))])
    faces = {1: (22, [20, 10, 20], [0, 0, 1], [], 0, 0, 1),
             2: (22, [20, 10, 10], [0, 0, 1], [], 0, 0, 1),
             5: (16, [20, 10, 15], [0, 0, 1], [], 3, 0, -1)}
    model = NS(AskFaceData=faces.get, AskFeatLocation=lambda _: [20, 10, 20],
               AskFeatDirection=lambda _: ([0, 0, -1], []),
               AskPointContainment=lambda pt, tag: 1 if tag == 1 or pt[2] < 10 else 2)
    def arc(tag):
        return NS(ArcCenter=[20, 10, 20 if tag == 3 else 10], Radius=3, MatrixTag=8)
    uf = NS(Modeling=model, Curve=NS(AskArcData=arc),
            Csys=NS(AskMatrixValues=lambda _: [1,0,0,0,1,0,0,0,1]),
            ModlFeatures=NS(AskSimpleHoleParms=lambda *_: ("a=6", "b=10", "c=0", 0),
                            CreateSimpleHole=Mock(return_value=7)))
    nx = NS(BasePart=NS(Units=NS(Millimeters=1)), Edge=NS(EdgeType=NS(Circular=4)),
            UF=NS(UFSession=NS(GetUFSession=lambda: uf)),
            Session=NS(MarkVisibility=NS(Invisible=1)))
    part = NS(Tag=9, ComponentAssembly=NS(RootComponent=None), Bodies=[body],
              PartUnits=1, Features=[feature])
    session = NS(Parts=NS(Work=part, Display=part), SetUndoMark=Mock(return_value=10),
                 UndoToMark=Mock(), DeleteUndoMark=Mock())
    return nx, session, uf, edges


class HoleProfile(TestCase):
    def test_invalid_dimensions_and_fields(self):
        for change in [
            dict(axis=[0]*3), dict(origin=[True,0,0]), dict(origin=[1,2]),
            dict(diameter="6"), dict(depth=float("inf")), dict(through=1),
            dict(tip_angle=0), dict(through=True, tip_angle=118),
            dict(form="counterbore"), dict(form="simple", head_angle=90),
            dict(form="counterbore", head_diameter=6, head_depth=2),
            dict(form="counterbore", head_diameter=10, head_depth=10),
            dict(form="countersink", head_diameter=8, head_angle=180),
            dict(form="countersink", head_diameter=32, head_angle=90),
            dict(form="other"), dict(file="unsupported"),
        ]:
            with self.subTest(change=change), self.assertRaises(ValueError):
                holes.validate(spec(**change))

    def test_axial_dimensions_and_volumes(self):
        p = holes.validate(spec())
        self.assertEqual(p, holes.validate(p))
        self.assertEqual(p["axis"], [0., 0., -1.])
        self.assertEqual(holes._tip(p), 0)
        self.assertAlmostEqual(holes._volume(p), math.pi*90)
        p = holes.validate(spec(form="counterbore", head_depth=3, head_diameter=10,
                                tip_angle=90))
        self.assertAlmostEqual(holes._tip_depth(p), 3.)
        self.assertAlmostEqual(holes._volume(p), math.pi*(25*3 + 9*7 + 9*3/3))
        p = holes.validate(spec(form="countersink", head_angle=90, head_diameter=10,
                                through=True))
        self.assertAlmostEqual(holes._head_depth(p), 2.)
        self.assertAlmostEqual(holes._volume(p), math.pi*(9*8 + 2*(25+15+9)/3))

    def test_readback_rejects_changed_position_or_geometry(self):
        nx, session, uf, edges = fixture()
        self.assertTrue(holes.verify(nx, session, spec())["verified"])
        for change in (dict(depth=9), dict(through=True), dict(diameter=6.5),
                       dict(axis=[0, 1, 0]), dict(origin=[20, 10, 19.9]), dict(tip_angle=118)):
            with self.subTest(change=change), self.assertRaises(ValueError):
                holes.verify(nx, session, spec(**change))
        with patch.object(session.Parts.Work.Features[0], "Suppressed", True), self.assertRaises(ValueError):
            holes.verify(nx, session, spec())
        with patch.object(uf.Modeling, "AskPointContainment", return_value=2), self.assertRaises(ValueError):
            holes.verify(nx, session, spec())
        edges.pop()
        with self.assertRaises(ValueError):
            holes.verify(nx, session, spec())

    def test_invalid_context_and_missing_api(self):
        nx, session, uf, _ = fixture()
        part = session.Parts.Work
        for field, value in (("Bodies", part.Bodies*2), ("PartUnits", 2),
                             ("ComponentAssembly", NS(RootComponent=True))):
            with patch.object(part, field, value), self.assertRaises(ValueError):
                holes.apply(nx, session, spec())
        with patch.object(uf.Modeling, "AskPointContainment", return_value=2), self.assertRaises(ValueError):
            holes.apply(nx, session, spec())
        with patch.object(holes, "_support", return_value=1), self.assertRaises(RuntimeError):
            holes.apply(nx, session, spec(form="counterbore", head_depth=1, head_diameter=8))
        session.SetUndoMark.assert_not_called()

    def test_volume_postcondition_rollback(self):
        nx, session, uf, _ = fixture()
        with patch.object(holes, "_support", return_value=1), patch.object(
                holes.solid_ops, "measure", return_value={"volume_mm3": 500}):
            with self.assertRaisesRegex(RuntimeError, "volume mismatch"):
                holes.apply(nx, session, spec())
        uf.ModlFeatures.CreateSimpleHole.assert_called_once_with(
            [20.,10.,20.], [0.,0.,-1.], "6", "10", "0", 1, 0)
        session.UndoToMark.assert_called_once_with(10, None)
        session.DeleteUndoMark.assert_called_once_with(10, None)
