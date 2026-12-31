"""Check step transaction semantics without importing Siemens libraries."""
import ast
from copy import deepcopy
from pathlib import Path
from types import SimpleNamespace as NS
import unittest
from unittest.mock import Mock

import repair771
import step_retry771 as retry


class NXException(Exception):
    pass


STEPS = [
    ("plate", "add", "poly", "Z", 0, 5, [(0, 0), (8, 0), (8, 5), (0, 5)]),
    ("hole", "cut", "cyl", "Z", 0, 5, 4, 2, 1),
]


class Transaction(unittest.TestCase):
    def setUp(self):
        self.nx = NS(Session=NS(MarkVisibility=NS(Invisible=1)))
        self.first = NS(Tag=5, IsSolidBody=True, volume=200)
        self.part = NS(Tag=1, Bodies=[self.first], Features=[NS(Tag=10)], Expressions=[], Curves=[])
        self.marks = {}
        self.session = NS(Parts=NS(Work=self.part, Display=self.part),
                          SetUndoMark=Mock(side_effect=self.mark),
                          UndoToMark=Mock(side_effect=self.undo),
                          DeleteUndoMark=Mock(side_effect=self.delete))
        self.guard = Mock()
        self.events = []
        self.diagnose = Mock(wraps=repair771.diagnose)

    def mark(self, visibility, title):
        self.assertEqual(visibility, 1)
        key = object()
        self.marks[key] = deepcopy(vars(self.part))
        return key

    def undo(self, key, name):
        vars(self.part).update(deepcopy(self.marks[key]))

    def delete(self, key, name):
        self.marks.pop(key)

    @staticmethod
    def measure(body):
        return dict(bounds_mm=[0, 0, 0, 8, 5, 5], volume_mm3=body.volume,
                    area_mm2=210, edge_count=12, face_count=6)

    def perform(self, apply, index=2):
        return retry.run(self.nx, self.session, self.part, index, STEPS, apply,
                         self.diagnose, self.measure, self.guard, self.events)

    @staticmethod
    def failed(step, body, phase):
        phase("boolean")
        body.volume -= 1
        raise NXException("Boolean operation failed")

    def test_embedded_syntax(self):
        ast.parse(Path(retry.__file__).read_bytes(), feature_version=(3, 7))

    def test_normal_cut_no_retry(self):
        def apply(step, body, phase):
            phase("boolean")
            body.volume -= 10
        self.assertEqual(self.perform(apply).volume, 190)
        self.assertFalse(self.events or self.marks)
        self.session.UndoToMark.assert_not_called()
        self.diagnose.assert_not_called()

    def test_retry_fetches_fresh_body_after_verified_restore(self):
        def apply(step, body, phase):
            if body is self.first:
                self.part.Curves.append(NS(Tag=20))
                self.failed(step, body, phase)
            self.assertEqual(self.part.Curves, [])
            self.assertEqual(body.volume, 200)
            self.assertEqual(step[4:6], (-.25, 5.25))
            phase("boolean")
            body.volume -= 10
        self.assertEqual(self.perform(apply).volume, 190)
        self.assertEqual(self.events[0]["outcome"], "recovered")
        self.assertEqual(self.events[0]["strategy"], "extend_through")
        self.assertFalse(self.marks)
        self.assertEqual(self.session.UndoToMark.call_count, 1)
        self.assertEqual(self.session.DeleteUndoMark.call_count, 2)

    def test_blank_undo_includes_loose_curves(self):
        self.part.Bodies.clear()
        self.part.Features.clear()

        def apply(step, body, phase):
            self.assertIsNone(body)
            self.assertFalse(self.part.Curves)
            if step == STEPS[0]:
                self.part.Curves.append(NS(Tag=22))
                raise NXException("Invalid section")
            self.part.Bodies.append(self.first)
        self.assertIs(self.perform(apply, 1), self.first)
        self.assertEqual(self.events[0]["strategy"], "reverse_profile")

    def test_retry_fails_once_then_restores_and_stops(self):
        with self.assertRaises(NXException):
            self.perform(self.failed)
        self.assertEqual(self.session.UndoToMark.call_count, 2)
        self.assertEqual(self.part.Bodies[0].volume, 200)
        self.assertFalse(self.marks)
        self.assertEqual(len(self.events), 1)
        self.assertEqual(self.events[0]["outcome"], "retry_failed")
        self.diagnose.assert_called_once()

    def test_fourth_failure_falls_back_to_outer_handler(self):
        self.events.extend([dict(outcome="recovered") for _ in range(3)])
        with self.assertRaises(NXException):
            self.perform(self.failed)
        self.assertEqual(self.events[-1]["outcome"], "budget_exhausted")
        self.assertEqual(self.session.SetUndoMark.call_count, 1)
        self.assertFalse(self.marks)

    def test_undo_failure_is_uncertain(self):
        self.session.UndoToMark.side_effect = RuntimeError()
        with self.assertRaises(retry.RollbackUncertain) as error:
            self.perform(self.failed)
        self.assertEqual(error.exception.step_index, 2)
        self.assertEqual(self.events[0]["outcome"], "rollback_uncertain")
        self.diagnose.assert_not_called()

    def test_restore_must_match_shape_and_tags(self):
        for key in ["Curves", "Features", "Expressions", "volume", "Tag"]:
            with self.subTest(key=key):
                def corrupt(mark, name):
                    self.undo(mark, name)
                    if key in ("volume", "Tag"):
                        setattr(self.part.Bodies[0], key, 88)
                    else:
                        getattr(self.part, key).append(NS(Tag=91))
                self.session.UndoToMark.side_effect = corrupt
                with self.assertRaises(retry.RollbackUncertain):
                    self.perform(self.failed)
                self.diagnose.assert_not_called()

    def test_no_undo_or_boolean_after_part_changes(self):
        def switch(step, body, phase):
            self.session.Parts.Display = NS(Tag=8)
            phase("boolean")
            body.volume = 10
        with self.assertRaises(retry.RollbackUncertain):
            self.perform(switch)
        self.assertEqual(self.first.volume, 200)
        self.session.UndoToMark.assert_not_called()
        self.diagnose.assert_not_called()

    def test_no_operation_on_initial_guard_failure(self):
        self.guard.side_effect = TimeoutError()
        with self.assertRaises(TimeoutError):
            self.perform(self.failed)
        self.session.SetUndoMark.assert_not_called()

    def test_bad_result_does_not_trigger_repair(self):
        for volume in [200, 201, 0, float("nan")]:
            with self.assertRaises(ValueError):
                self.perform(lambda step, body, phase: setattr(body, "volume", volume))
            self.assertEqual(self.part.Bodies[0].volume, 200)
            self.assertEqual(self.events[-1]["phase"], "verify")
            self.diagnose.assert_not_called()

    def test_unclassified_error_does_not_disclose_text(self):
        with self.assertRaises(RuntimeError):
            self.perform(Mock(side_effect=RuntimeError("local private path")))
        self.assertEqual(self.events[0]["outcome"], "no_retry")
        self.assertNotIn("private", str(self.events))
        self.assertFalse(self.marks)
