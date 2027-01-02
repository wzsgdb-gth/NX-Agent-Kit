# SPDX-License-Identifier: LicenseRef-NXAK-Personal-1.1
"""Offline tests of path fillet construction, measurement and failure handling."""
import math
from types import SimpleNamespace as NS
from unittest import TestCase
from unittest.mock import Mock, patch

import path_sweep776 as sw


def spec(**changes):
    return dict(dict(points=[[0, 0, 0], [60, 0, 0], [60, 50, 0], [60, 50, 40]],
                     bend_radii=[10, 12], od=8, id=4), **changes)


class Tube(TestCase):
    def test_volume_and_setbacks(self):
        length = 60+50+40-2*(10+12)+11*math.pi
        self.assertAlmostEqual(sw.volume(spec()), 12*math.pi*length)
        self.assertAlmostEqual(sw.volume(spec(id=0)), 16*math.pi*length)
        path = list(sw._segments(sw.validate(spec())))
        self.assertEqual(len(path), 5)
        self.assertTrue(sw._near(path[1]["start"], [50, 0, 0]))
        self.assertTrue(sw._near(path[1]["end"], [60, 10, 0]))
        self.assertTrue(sw._near(path[3]["centre"], [60, 38, 12]))
        self.assertAlmostEqual(sw.volume(spec(points=[[0, 0, 0], [3, 4, 0]], bend_radii=[])),
                               60*math.pi)

    def test_bounds(self):
        for change in [dict(od=0), dict(od=True), dict(id=8), dict(id=-1),
                       dict(id=.001), dict(bend_radii=[]), dict(bend_radii=[4, 10]),
                       dict(bend_radii=[35, 20]), dict(bend_radii=[10, float("nan")]),
                       dict(points=[]), dict(points=[[0, 0, 0]]*33), dict(extra={}),
                       dict(points=[[0, 0, 0], [30, 0, 0], [60, 0, 0]], bend_radii=[10]),
                       dict(points=[[0, 0, 0], [30, 0, 0], [0, 0, 0]], bend_radii=[10])]:
            with self.subTest(change=change), self.assertRaises(ValueError):
                sw.validate(spec(**change))

    def test_orientation_and_reversal(self):
        p = sw.validate(spec(points=[[0, 0, 0], [60, 0, 0], [60, 50, 0]], bend_radii=[10]))

        def point(x, y):
            return NS(X=x, Y=y, Z=0.)

        arc = NS(CenterPoint=point(50, 10), Radius=10, StartAngle=-math.pi/2, EndAngle=0,
                 Matrix=NS(Element=NS(Xx=1, Xy=0, Xz=0, Yx=0, Yy=1, Yz=0)),
                 GetLength=lambda: 5*math.pi)
        a = NS(StartPoint=point(50, 0), EndPoint=point(0, 0), GetLength=lambda: 50)
        b = NS(StartPoint=point(60, 10), EndPoint=point(60, 50), GetLength=lambda: 40)
        self.assertEqual(len(sw._check_path([b, arc, a], p)), 3)
        with self.assertRaises(ValueError):
            sw._check_path([a, b, arc, a], p)
        arc.Radius = 9
        with self.assertRaises(ValueError):
            sw._check_path([a, b, arc], p)

    def test_torus_anchor_can_be_anywhere_on_axis(self):
        p = sw.validate(spec(id=0))
        arc = list(sw._segments(p))[1]
        torus = (19, [50, 10, 1], [0, 0, -1], [], 10, 4, 1)
        cap = (22, [], [], [], 0, 0, 1)
        data = [torus, cap, cap]
        body = NS(GetFaces=lambda: [NS(Tag=i) for i in range(3)])
        uf = NS(Modeling=NS(AskFaceData=data.__getitem__))
        sw._surfaces(uf, body, [arc], p)
        torus[1][1] -= .05
        with self.assertRaises(ValueError):
            sw._surfaces(uf, body, [arc], p)

    def test_rollback(self):
        nx = NS(Session=NS(MarkVisibility=NS(Invisible=0)))
        s = NS(SetUndoMark=Mock(return_value=5), UndoToMark=Mock(), DeleteUndoMark=Mock())
        part = NS(Tag=8, Bodies=[], Sketches=[])
        with patch.object(sw, "_part", return_value=part), patch.object(sw, "_create"), \
                patch.object(sw, "verify", side_effect=ValueError), self.assertRaises(ValueError):
            sw.apply(nx, s, spec())
        s.UndoToMark.assert_called_once_with(5, None)
        s.DeleteUndoMark.assert_called_once_with(5, None)
