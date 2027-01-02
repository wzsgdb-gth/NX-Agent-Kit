# SPDX-License-Identifier: LicenseRef-NXAK-Personal-1.1
"""Synthetic geometry and transaction checks. No NX dependency."""
import math
from types import SimpleNamespace as NS
from unittest import TestCase
from unittest.mock import Mock, patch

import internal_thread776 as helix


def spec(**changes):
    p = dict(origin=[0, 0, 0], axis=[0, 0, 2], major=12, minor=11, pitch=1,
             internal=True, length=9)
    return dict(p, **changes)


def surface(sign, root=6, crest=5.5, pitch=1):
    def inside(pt, tag):
        x, y, z = pt
        phase = z/pitch - sign*math.atan2(y, x)/math.tau
        flank = crest + (3/8-abs(phase-round(phase)))*math.sqrt(3)*pitch
        radius = max(crest, min(root, flank))
        return 1 if math.hypot(x, y) > radius else 2
    return NS(AskPointContainment=inside)


class TestInternalThread(TestCase):
    def test_bounds(self):
        data = spec()
        del data["length"]
        with self.assertRaises(ValueError):
            helix.validate(data)
        for bad in [dict(internal=False), dict(length=3), dict(length=41),
                    dict(pitch=float("nan")), dict(pitch="1"), dict(minor=11.3),
                    dict(minor=10), dict(axis=[0]*3), dict(major=True),
                    dict(script="x"), dict(hand="other")]:
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                helix.validate(spec(**bad))

    def test_profiles(self):
        p = helix.validate(spec(axis=[3, 4, 0], hand="left"))
        rows = list(helix._sections(p))
        self.assertEqual(len(rows), 217)
        self.assertAlmostEqual(rows[0][0][2], 6)
        self.assertAlmostEqual(rows[6][0][2], 0)
        for a, b in zip(rows[0], rows[-1]):
            self.assertAlmostEqual(b[0]-a[0], 5.4)
            self.assertAlmostEqual(b[1]-a[1], 7.2)
            self.assertAlmostEqual(b[2]-a[2], 0)

    def test_solid_probe(self):
        for hand, sign in (("left", -1), ("right", 1)):
            p = helix.validate(spec(hand=hand))
            checks = helix._geometry(surface(sign), 1, p)
            self.assertAlmostEqual(checks["measured_pitch_mm"], 1)
            self.assertAlmostEqual(checks["quarter_turn_mm"], sign/4)
            self.assertGreaterEqual(checks["roots_checked"], 4)

    def test_reject_wrong_geometry(self):
        for model in [surface(-1), surface(1, root=6.1), surface(1, crest=5.6),
                      surface(1, pitch=1.25), surface(1, root=5.5),
                      NS(AskPointContainment=lambda *args: 0)]:
            with self.assertRaises(ValueError):
                helix._geometry(model, 1, helix.validate(spec()))

    def test_wall_check(self):
        p = helix.validate(spec())
        helix._wall(surface(1), 1, p)
        with self.assertRaisesRegex(ValueError, "wall"):
            helix._wall(NS(AskPointContainment=lambda *args: 2), 1, p)

    def test_runout_before_change(self):
        with patch.object(helix.sym, "_context", return_value=(None, None, 1, 2, 9, [], True, False)):
            with self.assertRaisesRegex(ValueError, "runout"):
                helix.apply(None, None, spec())

    def test_failed_cut_rolls_back(self):
        nx = NS(Session=NS(MarkVisibility=NS(Invisible=1)))
        part = NS(Tag=3, Bodies=[NS(Tag=1)], Features=NS())
        s = Mock()
        s.Parts.Work = part
        s.SetUndoMark.return_value = 7
        context = (part, Mock(), 1, 2, 15, [], False, False)
        with patch.object(helix.sym, "_context", return_value=context), \
                patch.object(helix.solid_ops, "measure", return_value={"volume_mm3": 33}), \
                patch.object(helix, "_wall"), patch.object(helix, "_loft"), \
                patch.object(helix, "verify", return_value={"volume_mm3": 33}):
            with self.assertRaisesRegex(ValueError, "removed volume"):
                helix.apply(nx, s, spec())
        s.UndoToMark.assert_called_once_with(7, None)
        s.DeleteUndoMark.assert_called_once_with(7, None)
