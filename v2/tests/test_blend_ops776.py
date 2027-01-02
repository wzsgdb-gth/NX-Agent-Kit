# SPDX-License-Identifier: LicenseRef-NXAK-Personal-1.1
"""Offline tests of variable edge blend selection, controls and geometry."""
import math
from types import SimpleNamespace as NS
from unittest import TestCase
from unittest.mock import Mock, patch

import blend_ops776 as blend


def spec(**changes):
    return dict(dict(start=[0, 0, 0], end=[100, 0, 0], start_radius=3, end_radius=5), **changes)


def point(x, y, z):
    return NS(X=x, Y=y, Z=z)


def fixture():
    def section(x, r):
        return NS(GetVertices=lambda: (point(x, r, 0), point(x, 0, r)),
                  Tag=x+20, GetLength=lambda: math.pi*r/2)
    edge = NS(Tag=1, SolidEdgeType=1, GetVertices=lambda: (point(100, 0, 0), point(0, 0, 0)),
              GetFaces=lambda: [NS(Tag=2), NS(Tag=3)])
    body = NS(Tag=4, IsSolidBody=True, GetEdges=lambda: [edge])
    face = NS(GetEdges=lambda: [section(0, 3), section(100, 5)])
    feature = NS(Tag=5, FeatureType="BLEND", Suppressed=False, GetFaces=lambda: [face])
    builder = NS(GetNumberOfValidChainsets=lambda: 1,
                 GetChainset=lambda _: (NS(GetObjects=lambda: [edge]), NS()),
                 GetVariableRadiusDataNew=lambda _: ([NS(Value=0), NS(Value=100)],
                     [NS(Value=5), NS(Value=3)], [None, None], [False, False]),
                 Destroy=Mock())

    class Features(list):
        def CreateEdgeBlendBuilder(self, ft):
            return builder

    part = NS(Tag=6, PartUnits=1, ComponentAssembly=NS(RootComponent=None),
              Bodies=[body], Features=Features([feature]))

    def containment(pt, tag):
        if tag == body.Tag:
            return 2
        r = 3 if tag == 20 else 5
        return 1 if abs(math.hypot(pt[1]-r, pt[2]-r)-r) < .001 else 2

    m = NS(AskPointContainment=containment, AskFaceData=lambda t: (
        22, [], [0, 1, 0] if t == 2 else [0, 0, 1]))
    nx = NS(BasePart=NS(Units=NS(Millimeters=1)), Edge=NS(EdgeType=NS(Linear=1)),
            UF=NS(UFSession=NS(GetUFSession=lambda: NS(Modeling=m))),
            Session=NS(MarkVisibility=NS(Invisible=1)))
    session = NS(Parts=NS(Work=part, Display=part), SetUndoMark=Mock(return_value=9),
                 UndoToMark=Mock(), DeleteUndoMark=Mock())
    return nx, session, m, body, edge, builder


class VariableBlend(TestCase):
    def test_contract(self):
        for change in [dict(start_radius=x) for x in (0, True, 5, float("inf"), "2")] + [
                dict(end=[0, 0, 0]), dict(start=[0, 1]), dict(end=[False, 1, 2]), dict(extra=1)]:
            with self.subTest(change=change), self.assertRaises(ValueError):
                blend.validate(spec(**change))
        self.assertEqual(blend.validate(spec()), spec())

    def test_ordered_geometry_not_index(self):
        nx, session, m, body, edge, _ = fixture()
        self.assertEqual(blend._select(nx, m, body, spec()), (edge, 5, 3))
        body.GetEdges = lambda: [edge, edge]
        with self.assertRaisesRegex(ValueError, "ambiguous"):
            blend.apply(nx, session, spec())
        session.SetUndoMark.assert_not_called()

    def test_verify_after_reopen(self):
        nx, session, m, _, _, builder = fixture()
        self.assertEqual(blend.verify(nx, session, spec())["radii_mm"], {"start": 3, "end": 5})
        for change in [dict(start_radius=5, end_radius=3), dict(end_radius=4),
                       dict(end=[70, 0, 0])]:
            with self.subTest(change=change), self.assertRaises(ValueError):
                blend.verify(nx, session, spec(**change))
        m.AskPointContainment = lambda *args: 2
        with self.assertRaisesRegex(ValueError, "end section"):
            blend.verify(nx, session, spec())
        self.assertEqual(builder.Destroy.call_count, 5)

    def test_rollback(self):
        nx, session, *_ = fixture()
        with patch.object(blend.solid_ops, "measure", return_value={"volume_mm3": 7}), \
                patch.object(blend, "_create") as create, self.assertRaisesRegex(RuntimeError, "removal"):
            blend.apply(nx, session, spec())
        create.assert_called_once()
        session.UndoToMark.assert_called_once_with(9, None)
        session.DeleteUndoMark.assert_called_once_with(9, None)
