# SPDX-License-Identifier: LicenseRef-NXAK-Personal-1.1
"""Offline geometry, clearance and rollback tests."""
import math
from types import SimpleNamespace as NS
from unittest import TestCase
from unittest.mock import Mock, patch

import spring776 as spring


def spec(**changes):
    return dict(dict(origin=[10, 20, 30], axis=[0, 2, 0], radial=[3, 0, 0],
                     mean_diameter=30, wire_diameter=3, pitch=6, turns=3.25, hand="right"), **changes)


class Spring(TestCase):
    def test_wire_volume(self):
        expected = 2.25*math.pi*3.25*math.sqrt((30*math.pi)**2+36)
        self.assertAlmostEqual(spring.volume(spec()), expected)
        self.assertAlmostEqual(spring.volume(spec(hand="left")), expected)

    def test_handedness_and_oblique_frame(self):
        for hand, end in [("right", [10, 39.5, 15]), ("left", [10, 39.5, 45])]:
            p = spring.validate(spec(hand=hand))
            self.assertTrue(spring._near(spring._point(p, 0), [25, 20, 30]))
            self.assertTrue(spring._near(spring._point(p, p["turns"]), end))
        p = spring.validate(spec(axis=[1, 2, 3], radial=[2, -1, 0]))
        a = spring._point(p, 0)
        b = spring._point(p, 1)
        self.assertTrue(spring._near([x-y for x, y in zip(b, a)], [6*v for v in p["axis"]]))

    def test_bad_inputs_and_interturn_clearance(self):
        for change in [dict(axis=[0]*3), dict(axis=[1, 1, 0]), dict(radial=[1, 2]),
                       dict(origin=[1, 2, float("inf")]), dict(pitch=3.021),
                       dict(mean_diameter=2), dict(wire_diameter=30), dict(wire_diameter=True),
                       dict(turns=33), dict(turns=.1), dict(hand="unknown"), dict(source="file")]:
            with self.subTest(change=change), self.assertRaises(ValueError):
                spring.validate(spec(**change))

    def test_gauge(self):
        p = spring.validate(spec(turns=1))
        def contains(pt, tag):
            x, y, z = pt
            if y in (20, 26):
                return 3
            return 1 if abs(math.hypot(x-10, z-30)-15) < 1.5 else 2
        model = NS(AskPointContainment=contains)
        self.assertEqual(spring._gauge(model, NS(Tag=1), p), 3)
        model.AskPointContainment = lambda pt, tag: 3
        with self.assertRaisesRegex(ValueError, "thickness"):
            spring._gauge(model, NS(Tag=1), p)

    def test_failed_build_undo(self):
        nx = NS(Session=NS(MarkVisibility=NS(Invisible=0)))
        session = NS(SetUndoMark=Mock(return_value=8), UndoToMark=Mock(), DeleteUndoMark=Mock())
        with patch.object(spring, "_part", return_value=NS(Bodies=[], Sketches=[])), \
                patch.object(spring, "_create", side_effect=RuntimeError), self.assertRaises(RuntimeError):
            spring.apply(nx, session, spec())
        session.UndoToMark.assert_called_once_with(8, None)
        session.DeleteUndoMark.assert_called_once_with(8, None)
