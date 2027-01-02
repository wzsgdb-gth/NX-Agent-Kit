# SPDX-License-Identifier: LicenseRef-NXAK-Personal-1.1
"""Synthetic single-cylinder tests. No NX license required."""
from types import SimpleNamespace as NS
from unittest import TestCase
from unittest.mock import Mock, patch

import thread_ops776 as threads


def spec(**changes):
    data = dict(origin=[4, 3, 15], axis=[0, 0, -2], major=10, minor=8.5,
                pitch=1.5, length=12, internal=True)
    return dict(data, **changes)


def fixture():
    planar = NS(Tag=8)
    cyl = NS(Tag=9)
    body = NS(Tag=12, IsSolidBody=True, GetFaces=lambda: [cyl, planar])
    left, right = [NS(Tag=i, GetLength=lambda: 8.5*threads.math.pi, SolidEdgeType=2,
                      GetFaces=lambda: [cyl, planar]) for i in (3, 4)]
    cyl.GetEdges = lambda: [left, right]
    faces = {9: (16, [], [0., 0., -1.], [], 4.25, 0, -1),
             8: (22, [], [0., 0., 1.], [], 0, 0, 1)}

    def arc(tag):
        return NS(ArcCenter=[4., -3., -15. if tag == 3 else 0.], Radius=4.25, MatrixTag=2)

    values = dict(MajorDia=10., MinorDia=8.5, Pitch=1.5, TappedDia=8.5, Angle=60., Length=12.)
    data = NS(CylFace=9, StartFace=8, AxisDirection=[0, 0, -1], Rotation=1,
              NumStarts=1, Tapered=0, IncludeInstances=0, LengthFlag=0,
              Form="Metric", Method="Cut", **{k: k+"=expr" for k in values})
    feature = NS(Tag=22, FeatureType="SYMBOLIC_THREAD", Suppressed=False,
                 GetExpressions=lambda: [NS(Name=k, Value=v) for k, v in values.items()])
    m = NS(AskFaceData=faces.get, AskSymbThreadParms=lambda tag: data,
           AskPointContainment=lambda pt, tag: 1 if pt[0] > 8.25 else 2,
           CreateSymbThread=Mock(return_value=22))
    uf = NS(Modeling=m, Curve=NS(AskArcData=arc),
            Csys=NS(AskMatrixValues=lambda tag: [1, 0, 0, 0, -1, 0, 0, 0, -1]))
    nx = NS(UF=NS(UFSession=NS(GetUFSession=lambda: uf), Modl=NS(SymbThreadData=NS)),
            BasePart=NS(Units=NS(Millimeters=1)), Edge=NS(EdgeType=NS(Circular=2)),
            Session=NS(MarkVisibility=NS(Invisible=0)))
    part = NS(Tag=42, Features=[feature], Bodies=[body], PartUnits=1,
              ComponentAssembly=NS(RootComponent=None))
    session = NS(Parts=NS(Work=part, Display=part), SetUndoMark=Mock(return_value=4),
                 UndoToMark=Mock(), DeleteUndoMark=Mock())
    return nx, session, data, values, m


class ThreadOps(TestCase):
    def test_validate(self):
        self.assertEqual(threads.validate(spec())["axis"], [0, 0, -1])
        for changes in (dict(internal=1), dict(major=True), dict(minor="8.5"),
                        dict(major=8), dict(hand="LH"), dict(axis=[0, 0, 0]),
                        dict(axis=[0, float("nan"), 1]), dict(length=float("inf")),
                        dict(length=1.), dict(extra="raw"), dict(pitch=0), dict(origin=[1, 2])):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                threads.validate(spec(**changes))

    def test_geometry_and_readback(self):
        nx, session, data, _, m = fixture()
        result = threads.verify(nx, session, spec())
        self.assertTrue(result["verified"])
        self.assertEqual(result["cylinder_length_mm"], 15.)
        self.assertFalse(result["helical_cut"])
        for changes in (dict(major=10.1), dict(minor=8), dict(length=18), dict(hand="left"),
                        dict(axis=[0, 0, 1]), dict(origin=[3, 4, 15]), dict(pitch=2),
                        dict(internal=False, major=8.5, minor=7.5)):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                threads.verify(nx, session, spec(**changes))
        with self.assertRaises(ValueError):
            threads.apply(nx, session, spec())
        m.CreateSymbThread.assert_not_called()
        data.StartFace = 0
        with self.assertRaises(ValueError):
            threads.verify(nx, session, spec())

    def test_reject_context_and_material_errors(self):
        nx, session, _, _, m = fixture()
        part = session.Parts.Work
        with patch.object(part.Features[0], "Suppressed", True), self.assertRaises(ValueError):
            threads.verify(nx, session, spec())
        for field, value in (("PartUnits", 2), ("Bodies", part.Bodies*2),
                             ("ComponentAssembly", NS(RootComponent=True))):
            with patch.object(part, field, value), self.assertRaises(ValueError):
                threads.verify(nx, session, spec())
        m.AskPointContainment = lambda *args: 1
        with self.assertRaises(ValueError):
            threads.verify(nx, session, spec())

    def test_rollback_on_expression_mismatch(self):
        nx, session, _, values, m = fixture()
        features = session.Parts.Work.Features
        feature = features.pop()
        def wrong(_):
            features.append(feature)
            values["Length"] = 6.
            return feature.Tag
        m.CreateSymbThread.side_effect = wrong
        with patch.object(threads.solid_ops, "measure", return_value={}), self.assertRaises(ValueError):
            threads.apply(nx, session, spec())
        session.UndoToMark.assert_called_once_with(4, None)
        session.DeleteUndoMark.assert_called_once_with(4, None)

    def test_modern_validation(self):
        params = threads.validate(spec())
        actual = dict(cyl=9, start=8, internal=True, reverse=True, right=True, left=False,
                      fixed=True, full=False, symbolic=True, manual=True, method="Cut",
                      starts=1, tapered=False, Pitch=1.5, Length=12., MajorDia=10.,
                      MinorDia=8.5, TappedDia=8.5, Angle=60.)
        threads._modern_verify(actual, 8, True, params)
        for key, value in (("fixed", False), ("reverse", False), ("internal", False),
                           ("start", 3), ("Pitch", 1.2), ("Length", 15), ("symbolic", False)):
            with self.subTest(field=key), self.assertRaises(ValueError):
                threads._modern_verify(dict(actual, **{key: value}), 8, True, params)

    def test_unavailable_binding_does_not_start_operation(self):
        nx, session, _, _, m = fixture()
        del m.CreateSymbThread
        with self.assertRaisesRegex(ValueError, "unavailable"):
            threads.apply(nx, session, spec())
        session.SetUndoMark.assert_not_called()
