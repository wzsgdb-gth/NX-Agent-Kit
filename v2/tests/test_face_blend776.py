# SPDX-License-Identifier: LicenseRef-NXAK-Personal-1.1
"""Synthetic face selection, native controls, tangency and rollback checks."""
from types import SimpleNamespace as NS
from unittest import TestCase
from unittest.mock import Mock, patch

import face_blend776 as blend


def spec(**updates):
    return dict(dict(first=[60, 30, 20], second=[60, 0, 10], side="convex", radius=3), **updates)


def fixture():
    x, y, z = [NS(Tag=i, SolidEdgeType=1) for i in (10, 11, 12)]
    a = NS(Tag=1, GetEdges=lambda: [x])
    b = NS(Tag=2, GetEdges=lambda: [y])
    surface = NS(Tag=3, GetEdges=lambda: [x, y])
    data = {1: (22, [60, 30, 20], [0, 0, 1], [], 0, 0, 1),
            2: (22, [60, 0, 10], [0, -1, 0], [], 0, 0, 1),
            3: (16, [60, 3, 17], [1, 0, 0], [], 3, 0, 1)}
    m = NS(AskFaceData=data.get, AskPointContainment=lambda pt, tag:
           1 if pt == data[tag][1] else 2)
    body = NS(Tag=4, IsSolidBody=True, GetFaces=lambda: [a, b, surface])
    ft = NS(FeatureType="FACE_BLEND", Suppressed=False, GetFaces=lambda: [surface])
    builder = NS(FaceBlendDefineType=1, BlendType=2, CrossSectionType=3,
                 CircularCrossSection=NS(Radius=NS(Value=3)),
                 FirstFaceCollector=NS(GetObjects=lambda: [a]),
                 SecondFaceCollector=NS(GetObjects=lambda: [b]), Destroy=Mock())

    class Features(list):
        def CreateFaceBlendBuilder(self, feature):
            return builder

    part = NS(Tag=5, PartUnits=1, ComponentAssembly=NS(RootComponent=None),
              Bodies=[body], Features=Features([ft]))
    fb = NS(DefiningType=NS(BlendTwoFace=1), Type=NS(RollingBall=2),
            CrossSectionOption=NS(Circular=3))
    nx = NS(BasePart=NS(Units=NS(Millimeters=1)), Edge=NS(EdgeType=NS(Linear=1)),
            Features=NS(FaceBlendBuilder=fb), Session=NS(MarkVisibility=NS(Invisible=1)),
            UF=NS(UFSession=NS(GetUFSession=lambda: NS(Modeling=m))))
    session = NS(Parts=NS(Work=part, Display=part), SetUndoMark=Mock(return_value=7),
                 UndoToMark=Mock(), DeleteUndoMark=Mock())
    return nx, session, builder, data, a, b, z


class FaceBlend(TestCase):
    def test_contract(self):
        for update in [dict(radius=x) for x in (.01, True, float("inf"), "3")] + [
                dict(first=[0, 0]), dict(first=[60, 0, 10]), dict(second=[True, 2, 3]),
                dict(side="any"), dict(extra=1)]:
            with self.subTest(update=update), self.assertRaises(ValueError):
                blend.validate(spec(**update))
        self.assertEqual(blend.validate(spec()), spec())

    def test_adjacent_planes_required(self):
        nx, session, *_ = fixture()
        with self.assertRaisesRegex(ValueError, "shared straight"):
            blend.apply(nx, session, spec())
        session.SetUndoMark.assert_not_called()

    def test_reopen_controls_and_geometry(self):
        nx, session, builder, data, *_ = fixture()
        self.assertEqual(blend.verify(nx, session, spec())["radius_mm"], 3)
        for change in [dict(side="concave"), dict(radius=2),
                       dict(first=spec()["second"], second=spec()["first"])]:
            with self.subTest(change=change), self.assertRaises(ValueError):
                blend.verify(nx, session, spec(**change))
        data[3][1][1] += .1
        with self.assertRaisesRegex(ValueError, "tangent"):
            blend.verify(nx, session, spec())
        self.assertEqual(builder.Destroy.call_count, 5)

    def test_cut_normals_already_oriented(self):
        nx, session, builder, data, *_ = fixture()
        data[1] = (22, [60, 15, 10], [0, 0, 1], [], 0, 0, -1)
        data[2] = (22, [60, 30, 15], [0, -1, 0], [], 0, 0, -1)
        data[3] = (16, [60, 27, 13], [-1, 0, 0], [], 3, 0, -1)
        p = spec(first=data[1][1], second=data[2][1], side="concave")
        self.assertTrue(blend.verify(nx, session, p)["verified"])

    def test_rollback(self):
        nx, session, _, _, a, b, z = fixture()
        a.GetEdges = b.GetEdges = lambda: [z]
        with patch.object(blend.solid_ops, "measure", return_value={"volume_mm3": 5}), \
                patch.object(blend, "_create") as create, self.assertRaisesRegex(ValueError, "shared straight"):
            blend.apply(nx, session, spec())
        create.assert_called_once()
        session.UndoToMark.assert_called_once_with(7, None)
        session.DeleteUndoMark.assert_called_once_with(7, None)
