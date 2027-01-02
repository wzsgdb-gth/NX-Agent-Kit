# SPDX-License-Identifier: LicenseRef-NXAK-Personal-1.1
"""Synthetic constrained profile checks. No Siemens runtime required."""
from types import SimpleNamespace as NS
from unittest import TestCase
from unittest.mock import Mock, patch

import constrained776 as cp


def profile(**updates):
    p = dict(points=[[0, 0], [50, 0], [50, 15], [20, 15], [20, 40], [0, 40]], height=8)
    return dict(p, **updates)


class Orthogonal(TestCase):
    def test_area_regeneration_and_translation(self):
        p = profile()
        self.assertEqual(cp.volume(p), 10000)
        self.assertEqual(cp.volume(profile(points=list(reversed(p["points"])))), 10000)
        self.assertEqual(cp.volume(profile(points=[[x-800, y+150] for x, y in p["points"]])), 10000)
        q = profile(points=[[0, 0], [55, 0], [55, 16], [25, 16], [25, 45], [0, 45]], height=10)
        self.assertEqual(cp.volume(profile(regenerate=q)), 16050)
        self.assertEqual(cp._dimensions(q), {"nxak_side_01": 55, "nxak_side_02": 16,
                                            "nxak_side_03": 30, "nxak_side_04": 29,
                                            "nxak_height": 10})
        self.assertEqual(cp.validate(cp.validate(p)), p)

    def test_invalid_contour(self):
        for points in [
            [], [[0, 0]]*66, [[0, 0], [0, 1], [1, 1]], [[0], [0, 1], [1, 1], [1, 0]],
            [[0, 0], [0, 1], [1, 1], [1, 2]], [[0, 0], [0, 1], [1, 1], [1, True]],
            [[0, 0], [0, 1], [1, 1], [1, float("nan")]],
            [[0, 0], [10, 0], [10, 10], [5, 10], [5, -5], [0, -5]],
            [[0, 0], [10, 0], [10, 10], [5, 10], [5, .001], [0, .001]],
            [[0, 0], [10, 0], [10, 10], [1, 10], [1, 5], [0, 5], [0, 2], [0, 0]],
        ]:
            with self.subTest(points=points), self.assertRaises(ValueError):
                cp.volume(profile(points=points))

    def test_bounded_changes(self):
        for changes in [dict(height="8"), dict(height=0), dict(height=True), dict(extra={}),
                        dict(regenerate=profile()), dict(regenerate=profile(regenerate=profile())),
                        dict(regenerate=profile(points=list(reversed(profile()["points"])))),
                        dict(regenerate=profile(points=[[0, 0], [2, 0], [2, 2], [0, 2]]))]:
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                cp.validate(profile(**changes))

    def test_sketch_lines_are_order_independent(self):
        def pt(p):
            return NS(X=p[0], Y=p[1], Z=0.)

        lines = [NS(StartPoint=pt(a), EndPoint=pt(b)) for a, b in cp._pairs(profile()["points"])]
        sk = NS(GetAllGeometry=lambda: reversed(lines))
        cp._check_lines(sk, profile())
        lines[3].EndPoint.Y += .5
        with self.assertRaises(ValueError):
            cp._check_lines(sk, profile())

    def test_zero_dof_is_not_enough(self):
        nx = NS(Sketch=NS(Status=NS(WellConstrained=3, NotEvaluated=0)))
        for status in [(0, 0), (2, 0), (3, 1)]:
            with self.assertRaises(ValueError):
                cp._solved(nx, NS(GetStatus=lambda: status))
        sk = NS(GetStatus=Mock(side_effect=[(0, 0), (3, 0)]), CalculateStatus=Mock())
        cp._solved(nx, sk)
        sk.CalculateStatus.assert_called_once()

    def test_update_failure_rolls_back(self):
        p = profile(regenerate=profile(height=10))
        part = NS(Bodies=[], Sketches=[], Expressions=[NS(Name=k) for k in cp._dimensions(p)])
        nx = NS(Session=NS(MarkVisibility=NS(Invisible=0)))
        session = NS(SetUndoMark=Mock(return_value=123), UndoToMark=Mock(), DeleteUndoMark=Mock(),
                     UpdateManager=NS(DoUpdate=Mock(return_value=1)))
        with patch.object(cp, "_part", return_value=part), patch.object(cp, "_create"), \
                patch.object(cp, "verify"), self.assertRaisesRegex(RuntimeError, "rejected"):
            cp.apply(nx, session, p)
        session.UndoToMark.assert_called_once_with(123, None)
        session.DeleteUndoMark.assert_called_once_with(123, None)
