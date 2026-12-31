"""Offline checks of the guarded multi-hole task through the real journal dispatcher."""
import math
import time
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

import solid_ops as ops
import task_journal as journal


RING = dict(target="11", x=10, y=6, d=2, pcd=8, count=4, start_angle=0)
LINE = dict(target="11", x=15, y=6, d=2, dx=-5, dy=0, count=3)
BOUNDS = [0, 0, 0, 20, 12, 5]


class PatternCut(unittest.TestCase):
    def setUp(self):
        self.body = Mock(Tag=11, IsSolidBody=True)
        self.body.GetFaces.return_value = []
        self.body.GetEdges.return_value = []
        self.nx = Mock()
        self.session = Mock()
        self.part = self.session.Parts.Work
        self.part.Tag = self.session.Parts.Display.Tag = 8
        self.part.PartUnits = self.nx.BasePart.Units.Millimeters
        self.part.Bodies = [self.body]
        self.uf = self.nx.UF.UFSession.GetUFSession.return_value
        self.record = dict(volume_mm3=1200, area_mm2=800, bounds_mm=BOUNDS, face_count=6, edge_count=12)
        self.centers = []
        self.enterContext(patch.object(journal, "load_component", return_value=ops))
        self.enterContext(patch.object(ops, "measure", side_effect=lambda uf, body: self.record.copy()))
        self.enterContext(patch.object(ops, "create", side_effect=self.create))
        self.combine = self.enterContext(patch.object(ops, "combine", side_effect=self.subtract))
        self.data = dict(created=time.time(), id="a" * 32, job=dict(
            op="solid", kind="circular_through", params=RING.copy(),
            snapshot=ops.snapshot(self.part, self.uf, ops.bodies(self.part))))

    def create(self, nx, part, kind, params):
        self.assertEqual(kind, "cylinder")
        self.assertEqual(params["dir"], [0, 0, -1])
        self.assertEqual((params["origin"][2], params["h"], params["d"]), (5, 5, 2))
        self.centers.append(params["origin"][:2])
        part.Bodies.append(SimpleNamespace(Tag=12, IsSolidBody=True))

    def subtract(self, nx, part, target, cutter, operation):
        self.assertEqual(operation, "subtract")
        self.assertIs(target, self.body)
        self.assertIs(part.Bodies.pop(), cutter)
        self.record["volume_mm3"] -= 5 * math.pi
        self.record["area_mm2"] += 8 * math.pi
        self.record["face_count"] += 1
        self.record["edge_count"] += 2

    def dispatch(self, approve=lambda job: True, **kwargs):
        return journal.execute(self.nx, self.session, approve, self.data, **kwargs)

    def test_ring_in_one_undo_scope(self):
        self.assertTrue(self.dispatch())
        self.session.SetUndoMark.assert_called_once()
        self.session.UndoToMark.assert_not_called()
        self.assertEqual(len(self.centers), 4)
        for p, expected in zip(self.centers, ((14, 6), (10, 10), (6, 6), (10, 2))):
            for x, y in zip(p, expected):
                self.assertAlmostEqual(x, y)
        self.assertAlmostEqual(self.record["volume_mm3"], 1200 - 20 * math.pi)

    def test_negative_linear_step_and_preview(self):
        self.data["job"].update(kind="linear_through", params=LINE)
        self.assertEqual(self.dispatch(preview=lambda key: True), "rolled_back")
        self.assertEqual(self.centers, [[15, 6], [10, 6], [5, 6]])
        self.session.SetUndoMark.assert_called_once()
        self.session.UndoToMark.assert_called_once_with(self.session.SetUndoMark.return_value, None)

    def test_second_cut_failure_rolls_back_whole_task(self):
        def fail(*args):
            if len(self.centers) == 2:
                raise RuntimeError("cut failure")
            self.subtract(*args)
        self.combine.side_effect = fail
        with self.assertRaisesRegex(RuntimeError, "cut failure"):
            self.dispatch()
        self.assertEqual(self.combine.call_count, 2)
        self.session.SetUndoMark.assert_called_once()
        self.session.UndoToMark.assert_called_once_with(self.session.SetUndoMark.return_value, None)

    def test_partial_cut_rejected(self):
        def partial(*args):
            self.subtract(*args)
            self.record["volume_mm3"] += 1
        self.combine.side_effect = partial
        with self.assertRaisesRegex(RuntimeError, "isolated through hole"):
            self.dispatch()
        self.assertEqual(self.combine.call_count, 1)
        self.session.UndoToMark.assert_called_once()

    def test_denied_or_stale_after_review(self):
        self.assertFalse(self.dispatch(lambda job: False))
        def changed(job):
            self.record["volume_mm3"] -= 1
            return True
        with self.assertRaisesRegex(ValueError, "stale"):
            self.dispatch(changed)
        self.session.SetUndoMark.assert_not_called()
        self.assertFalse(self.centers)

    def test_invalid_ring_before_review(self):
        approve = Mock(return_value=True)
        for changes in ({"x": 4}, {"count": 33}, {"count": True}, {"start_angle": 361},
                        {"pcd": 2}, {"d": 0}, {"d": float("nan")}, {"target": "999"},
                        {"target": 11}, {"pcd": "8"}, {"offset": 0}):
            self.data["job"]["params"] = dict(RING, **changes)
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                self.dispatch(approve)
        self.data["job"]["params"] = RING
        self.data["job"]["snapshot"] = None
        with self.assertRaises(ValueError):
            self.dispatch(approve)
        approve.assert_not_called()
        self.session.SetUndoMark.assert_not_called()

    def test_signed_angles_and_diagonal_steps(self):
        self.assertEqual(ops.circular_points(dict(RING, start_angle=-90), BOUNDS)[0], (10, 2))
        self.assertEqual(ops.linear_points(dict(LINE, dx=-3, dy=2), BOUNDS),
                         [(15, 6), (12, 8), (9, 10)])
        for changes in ({"dy": 5}, {"dx": -2}, {"dx": 0}, {"dy": False}):
            with self.assertRaises(ValueError):
                ops.linear_points(dict(LINE, **changes), BOUNDS)
