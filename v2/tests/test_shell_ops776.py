# SPDX-License-Identifier: LicenseRef-NXAK-Personal-1.1
"""Offline tests of the shell contract and rollback. No NX process."""
from types import SimpleNamespace as NS
from unittest import TestCase
from unittest.mock import Mock, patch

import shell_ops776 as shell


def spec(**changes):
    return dict(dict(thickness=2, openings=[[60, 30, 20]],
                     walls=[dict(origin=[60, 30, 0], axis=[0, 0, 8])]), **changes)


def fixture():
    face = NS(Tag=1)
    body = NS(Tag=2, IsSolidBody=True, GetFaces=lambda: [face])
    ft = NS(Tag=3, Suppressed=False, FeatureType="SHELL",
            GetExpressions=lambda: [NS(Name="p3", Value=2.)])
    part = NS(Tag=4, PartUnits=1, ComponentAssembly=NS(RootComponent=None),
              Bodies=[body], Features=[ft])

    def containment(point, tag):
        if tag == face.Tag:
            return 1
        z = point[2]
        if z == 0 or (z == 2 and part.Features):
            return 3
        return 1 if 0 < z < (2 if part.Features else 20) else 2

    m = NS(AskPointContainment=containment,
           AskFaceData=lambda tag: (22, [0, 0, 20], [0, 0, 1], [0, 0, 20, 120, 60, 20], 0, 0, 1))
    uf = NS(Modeling=m, ModlFeatures=NS(AskHollowData=lambda *_: (
        .01, "p3=2", 1, [face.Tag], 0, [], 0, [], [])))
    nx = NS(BasePart=NS(Units=NS(Millimeters=1)), UF=NS(UFSession=NS(GetUFSession=lambda: uf)),
            Session=NS(MarkVisibility=NS(Invisible=1)))
    session = NS(Parts=NS(Work=part, Display=part), SetUndoMark=Mock(return_value=5),
                 UndoToMark=Mock(), DeleteUndoMark=Mock())
    return nx, session, uf


class Shells(TestCase):
    def test_spec(self):
        for change in [dict(thickness=x) for x in (.01, True, float("nan"), float("inf"), "2")] + [
            dict(openings=[[1, 2, 3]]*7), dict(openings=[[2, 3]]), dict(openings=None),
            dict(openings=[[60, 30, 0]]), dict(walls=[]), dict(walls=spec()["walls"]*13),
            dict(walls=[dict(origin=[0]*3, axis=[0]*3)]), dict(walls=[{}]), dict(extra=1),
        ]:
            with self.subTest(change=change), self.assertRaises(ValueError):
                shell.validate(spec(**change))
        p = shell.validate(spec(openings=[]))
        self.assertEqual(p["walls"][0]["axis"], [0., 0., 1.])
        self.assertEqual(shell.validate(p), p)

    def test_reopened(self):
        nx, session, uf = fixture()
        report = shell.verify(nx, session, spec())
        self.assertEqual(report["wall_probes_verified"], 1)
        self.assertEqual(report["openings_verified"], 1)
        for change in [dict(thickness=4), dict(openings=[]), dict(openings=[[150, 20, 20]]),
                       dict(openings=[[60, 30, 10]]),
                       dict(walls=[dict(origin=[60, 30, 0], axis=[0, 0, -1])])]:
            with self.subTest(change=change), self.assertRaises(ValueError):
                shell.verify(nx, session, spec(**change))
        session.Parts.Work.Features[0].Suppressed = True
        with self.assertRaises(ValueError):
            shell.verify(nx, session, spec())

    def test_preconditions(self):
        nx, session, uf = fixture()
        with self.assertRaisesRegex(ValueError, "active shell"):
            shell.apply(nx, session, spec())
        session.Parts.Work.Features = []
        with self.assertRaisesRegex(ValueError, "repeated"):
            shell.apply(nx, session, spec(openings=[[40, 30, 20], [20, 30, 20]]))
        session.Parts.Work.ComponentAssembly.RootComponent = object()
        with self.assertRaisesRegex(ValueError, "standalone"):
            shell.apply(nx, session, spec())
        session.SetUndoMark.assert_not_called()

    def test_rollback_after_native_commit(self):
        nx, session, uf = fixture()
        session.Parts.Work.Features = []
        with patch.object(shell.solid_ops, "measure", return_value={"volume_mm3": 144000}), \
                patch.object(shell, "_create") as create, self.assertRaisesRegex(ValueError, "active native"):
            shell.apply(nx, session, spec())
        create.assert_called_once()
        session.UndoToMark.assert_called_once_with(5, None)
        session.DeleteUndoMark.assert_called_once_with(5, None)
