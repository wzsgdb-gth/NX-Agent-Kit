"""Real ticket/receipt and guarded pattern transaction, with an in-memory NX double."""
import math
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch

import solid_ops as ops
import task_journal as journal


class Rollback(unittest.TestCase):
    def setUp(self):
        home = Path(self.enterContext(TemporaryDirectory())).resolve()
        self.enterContext(patch.object(Path, "home", return_value=home))
        self.nx, self.session = Mock(), Mock()
        self.part = self.session.Parts.Work
        self.part.Tag = self.session.Parts.Display.Tag = 80
        self.part.PartUnits = self.nx.BasePart.Units.Millimeters
        self.body = Mock(Tag=42, IsSolidBody=True)
        self.body.GetEdges.return_value = []
        self.body.GetFaces.return_value = []
        self.part.Bodies = [self.body]
        self.holes = []
        self.marks = []
        self.session.SetUndoMark.side_effect = self.mark
        self.session.UndoToMark.side_effect = self.undo
        self.enterContext(patch.object(journal, "load_component", return_value=ops))
        for attr in ("measure", "create", "combine"):
            self.enterContext(patch.object(ops, attr, side_effect=getattr(self, attr)))

    def mark(self, visibility, name):
        self.marks.append((list(self.holes), list(self.part.Bodies)))
        return len(self.marks)

    def undo(self, mark, name):
        self.assertEqual(mark, len(self.marks))
        self.assertIsNone(name)
        holes, bodies = self.marks[mark-1]
        self.holes[:] = holes
        self.part.Bodies[:] = bodies

    def measure(self, uf, body):
        self.assertIs(body, self.body)
        count = len(self.holes)
        return dict(bounds_mm=[0, 0, 0, 20, 12, 5], volume_mm3=1200-5*math.pi*count,
                    area_mm2=800+8*math.pi*count, face_count=6+count, edge_count=12+2*count)

    def create(self, nx, part, kind, params):
        self.assertEqual(kind, "cylinder")
        part.Bodies.append(Mock(Tag=43, IsSolidBody=True, xy=params["origin"][:2]))

    def combine(self, nx, part, target, cutter, mode):
        self.assertEqual(mode, "subtract")
        if cutter.xy in self.holes:
            raise RuntimeError("duplicate hole")
        self.assertIs(part.Bodies.pop(), cutter)
        self.holes.append(cutter.xy)

    def stage(self, x=3, y=6, dx=4):
        params = dict(target="42", count=2, x=x, y=y, dx=dx, dy=0, d=2)
        stamp = ops.snapshot(self.part, None, ops.bodies(self.part))
        return journal.stage(dict(op="solid", kind="linear_through",
                                  snapshot=stamp, params=params))["task_id"]

    def dispatch(self, preview=None):
        return journal.run(self.nx, self.session, lambda job: True, preview=preview)

    def verify(self, key, state):
        self.assertEqual(journal.task_status(key), dict(task_id=key, state=state))
        self.assertFalse(journal.ticket().exists())

    def test_commit_fail_rollback_continue(self):
        first = self.stage()
        self.assertIs(self.dispatch(), True)
        failed = self.stage(x=11, dx=-4)
        with self.assertRaisesRegex(RuntimeError, "duplicate hole"):
            self.dispatch()
        self.assertEqual(self.holes, [[3, 6], [7, 6]])
        self.assertEqual(self.part.Bodies, [self.body])
        self.session.UndoToMark.assert_called_once_with(2, None)
        self.verify(failed, "failed")
        last = self.stage(y=3)
        self.assertIs(self.dispatch(), True)
        self.assertEqual(self.holes, [[3, 6], [7, 6], [3, 3], [7, 3]])
        self.verify(first, "completed")
        self.verify(failed, "failed")
        self.verify(last, "completed")
        self.assertEqual(len({first, failed, last}), 3)

    def test_preview_only_reverts_current_action(self):
        kept = self.stage()
        self.assertIs(self.dispatch(), True)
        key = self.stage(y=3)
        preview = Mock(return_value=True)
        self.assertIs(self.dispatch(preview), False)
        preview.assert_called_once_with(key)
        self.verify(key, "rolled_back")
        self.verify(kept, "completed")
        self.assertEqual(self.holes, [[3, 6], [7, 6]])
        with self.assertRaises(FileNotFoundError):
            self.dispatch(preview)
        self.session.UndoToMark.assert_called_once_with(2, None)

    def test_work_change_during_preview_never_undoes_other_part(self):
        key = self.stage()

        def change(_):
            self.session.Parts.Display.Tag = 123
            return True

        self.assertIs(self.dispatch(change), False)
        self.verify(key, "rollback_uncertain")
        self.session.UndoToMark.assert_not_called()

    def test_preview_undo_error_is_uncertain_no_retry(self):
        key = self.stage()
        self.session.UndoToMark.side_effect = RuntimeError("mark unavailable")
        self.assertIs(self.dispatch(lambda _: True), False)
        self.verify(key, "rollback_uncertain")
        self.session.UndoToMark.assert_called_once_with(1, None)

    def test_preview_review_failure_never_claims_rollback(self):
        key = self.stage()
        self.assertIs(self.dispatch(Mock(side_effect=TimeoutError)), False)
        self.verify(key, "review_unavailable")
        self.session.UndoToMark.assert_not_called()

    def test_snapshot_changed_after_staging(self):
        key = self.stage()
        self.holes.append([15, 3])
        with self.assertRaisesRegex(ValueError, "stale"):
            self.dispatch()
        self.verify(key, "failed")
        self.session.SetUndoMark.assert_not_called()
        self.session.UndoToMark.assert_not_called()
