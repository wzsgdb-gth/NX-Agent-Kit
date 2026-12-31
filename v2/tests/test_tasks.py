import ast
import json
import math
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock, patch

import task_journal as tj


def xy(x, y):
    return {"x": x, "y": y}


def loop(points):
    return [
        [xy(*a), xy(*b)] for a, b in zip(points, points[1:] + points[:1], strict=True)
    ]


class Tasks(TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        home = patch.object(Path, "home", return_value=Path(tmp.name).resolve())
        home.start()
        self.addCleanup(home.stop)
        self.nx = Mock()
        self.session = Mock()
        self.part = self.session.Parts.Work
        self.part.Tag = self.session.Parts.Display.Tag = 1
        self.part.PartUnits = self.nx.BasePart.Units.Millimeters
        self.part.Bodies = []
        self.ex = self.part.Features.CreateExtrudeBuilder.return_value
        uf = self.nx.UF.UFSession.GetUFSession.return_value
        uf.ModlGeneral.AskBoundingBox.return_value = [0, 0, 0, 100, 60, 20]
        uf.Modeling.AskMassProps3d.return_value = [[200, (6000 - 64 * math.pi) / 50]]
        self.ex.CommitFeature.side_effect = lambda: self.part.Bodies.append(
            Mock(IsSolidBody=True, Tag=2, GetEdges=lambda: [], GetFaces=lambda: [])
        )
        self.job = {
            "op": "extrude",
            "distance": 20.0,
            "reverse": False,
            "offset": 0.0,
            "lines": loop([(0, 0), (100, 0), (100, 60), (0, 60)]),
            "circles": [[xy(x, y), 8] for x in (12, 88) for y in (12, 48)],
        }

    def execute(self, approve=lambda _: True):
        return tj.run(self.nx, self.session, approve)

    def test_nx_syntax(self):
        ast.parse(Path(tj.__file__).read_text(encoding="utf8"), feature_version=(3, 7))

    def test_four_holes(self):
        tj.stage(self.job)
        self.assertTrue(self.execute())
        self.assertEqual(self.part.Curves.CreateLine.call_count, 4)
        self.assertEqual(self.part.Curves.CreateArc.call_count, 4)
        self.assertEqual(
            self.part.Sections.CreateSection.return_value.AddToSection.call_count, 5
        )
        self.assertEqual(self.ex.Limits.EndExtend.Value.RightHandSide, "20.0")
        self.ex.Destroy.assert_called_once()
        self.part.Save.assert_not_called()
        self.assertFalse(tj.ticket().exists())

    def test_ring(self):
        tj.stage(
            dict(
                self.job,
                lines=[],
                circles=[[xy(0, 0), 40], [xy(0, 0), 16]],
                reverse=True,
                offset=3.0,
            )
        )
        with patch.object(tj, "load_component") as ops:
            ops.return_value.measure.return_value = {
                "volume_mm3": 336 * math.pi * 20,
                "bounds_mm": [-20, -20, -23, 20, 20, -3],
            }
            self.execute()
        self.nx.Vector3d.assert_any_call(0.0, 0.0, -1.0)
        self.assertEqual(self.ex.Limits.EndExtend.Value.RightHandSide, "23.0")

    def test_wrong_direction_undo(self):
        tj.stage(dict(self.job, reverse=True))
        with self.assertRaisesRegex(RuntimeError, "Z limits"):
            self.execute()
        self.session.UndoToMark.assert_called_once()

    def test_circle_limits(self):
        with self.assertRaises(ValueError):
            tj.profile([], [[xy(100000, 0), 200]])

    def test_missing_holes_undo(self):
        tj.stage(self.job)
        with patch.object(tj, "load_component") as ops:
            ops.return_value.measure.return_value = {"volume_mm3": 120000}
            with self.assertRaisesRegex(RuntimeError, "volume mismatch"):
                self.execute()
        self.session.UndoToMark.assert_called_once()

    def test_translated_clockwise_profile(self):
        points = [(99000, 99000), (99000, 99000.02), (99000.03, 99000)]
        for vertices in (points, points[::-1]):
            area = tj.profile_area(*tj.profile(loop(vertices), []))
            self.assertAlmostEqual(area, 0.0003, places=11)

    def test_open_chain(self):
        for path in (
            [(0, 0), (2, 0), (4, 0)],
            [(0, 0), (4, 4), (4, 0), (0, 4)],
            [(0, 0), (4, 0), (4, 4), (4, 0)],
        ):
            with self.assertRaises(ValueError):
                tj.chain(loop(path)[:-1], require_closed=False)
        path = [(10 * math.cos(i / 11), 10 * math.sin(i / 11)) for i in range(65)]
        with self.assertRaises(ValueError):
            tj.chain(loop(path)[:-1], require_closed=False)
        self.assertEqual(len(tj.chain(loop(path[:64]))), 64)

    def test_minimum_translated_edge(self):
        for x in (0, 10, 99000):
            tj.segment(xy(x, 0), xy(x + 0.01, 0))
            with self.assertRaises(ValueError):
                tj.segment(xy(x, 0), xy(x + 0.00999, 0))

    def test_concave_profile(self):
        path = [(0, 0), (4, 0), (2, 1), (4, 4), (0, 4)]
        for vertices in (path, path[::-1]):
            edges, rings = tj.profile(loop(vertices), [[xy(1, 1), 1]])
            self.assertAlmostEqual(tj.profile_area(edges, rings), 12 - math.pi / 4)
            with self.assertRaises(ValueError):
                tj.profile(loop(vertices), [[xy(3, 1), 0.1]])

    def test_contours(self):
        edges = self.job["lines"]
        for lines in (
            edges[:-1],
            loop([(0, 0), (1, 1), (0, 1), (1, 0)]),
            loop([(0, 0), (4, 0), (2, 0), (4, 4), (0, 4)]),
            loop([(0, 0), (1, 0), (2, 1e-8)]),
            loop([(0, 0), (4, 0), (2, 0.0005), (4, 4), (0, 4)]),
        ):
            with self.assertRaises(ValueError):
                tj.profile(lines, [])
        for circles in (
            [[xy(0, 1), 3]],
            [[xy(8, 8), 4], [xy(11, 8), 4]],
            [[xy(10, 10), float("nan")]],
        ):
            with self.assertRaises(ValueError):
                tj.profile(edges, circles)

    def test_rollback(self):
        tj.stage(self.job)
        self.ex.CommitFeature.side_effect = RuntimeError
        with self.assertRaises(RuntimeError):
            self.execute()
        self.ex.Destroy.assert_called_once()
        self.session.UndoToMark.assert_called_once()

    def test_cancel(self):
        tj.stage(self.job)
        self.assertFalse(self.execute(lambda _: False))
        self.session.SetUndoMark.assert_not_called()
        self.assertFalse(tj.ticket().exists())

    def test_switched_part(self):
        def switch(_):
            self.part.Tag = self.session.Parts.Display.Tag = 2
            return True

        tj.stage(self.job)
        with self.assertRaises(RuntimeError):
            self.execute(switch)
        self.session.SetUndoMark.assert_not_called()

    def test_expiry_and_duplicate(self):
        with patch("task_journal.time.time", return_value=1):
            tj.stage(self.job)
        with self.assertRaises(FileExistsError):
            tj.stage(self.job)
        with self.assertRaises(ValueError):
            self.execute()

    def test_path(self):
        for name in (
            "../a.prt",
            "C:/a.prt",
            "NUL.prt",
            "a.exe",
            "a.prt:stream",
            "a\\b.prt",
        ):
            with self.assertRaises(ValueError):
                tj.part_path(name)
        with self.assertRaises(ValueError):
            tj.stage({"op": "save", "path": "test.prt", "code": "test"})
        self.assertFalse(tj.ticket().exists())

    def test_new_open_save(self):
        filename = "底板.prt"
        path = tj.part_path(filename)
        tj.stage({"op": "new", "path": filename})
        self.execute()
        self.session.Parts.NewDisplay.assert_called_once_with(
            str(path), self.nx.Part.Units.Millimeters
        )
        path.touch()
        tj.stage({"op": "open", "path": filename})
        status = Mock(NumberUnloadedParts=0)
        self.session.Parts.OpenBaseDisplay.return_value = (self.part, status)
        self.execute()
        status.Dispose.assert_called_once()
        tj.stage({"op": "save", "path": filename})
        self.part.FullPath = str(path)
        self.part.Save.return_value.NumberUnsavedParts = 0
        self.execute()
        self.part.Save.return_value.Dispose.assert_called_once()

    def test_wrong_save(self):
        tj.stage({"op": "save", "path": "a.prt"})
        self.part.FullPath = str(tj.part_path("b.prt"))
        with self.assertRaises(ValueError):
            self.execute()
        self.part.Save.assert_not_called()

    def test_no_replace(self):
        tj.stage({"op": "new", "path": "a.prt"})
        tj.workspace().mkdir()
        tj.part_path("a.prt").touch()
        with self.assertRaises(ValueError):
            self.execute()
        self.session.Parts.NewDisplay.assert_not_called()

    def test_receipts(self):
        for approve, expected in [(False, "cancelled"), (True, "completed")]:
            key = tj.stage(self.job)["task_id"]
            self.assertEqual(tj.task_status(key)["state"], "pending_manual_review")
            self.execute(lambda _, decision=approve: decision)
            self.assertEqual(tj.task_status(key)["state"], expected)
        key = tj.stage(self.job)["task_id"]
        with self.assertRaises(ValueError):
            self.execute()
        self.assertEqual(tj.task_status(key)["state"], "failed")
        with self.assertRaises(ValueError):
            tj.task_status("../unknown")

    def test_reuse(self):
        tj.stage(self.job)
        content = tj.ticket().read_bytes()
        self.execute(lambda _: False)
        tj.ticket().write_bytes(content)
        with self.assertRaises(FileExistsError):
            self.execute()
        self.session.SetUndoMark.assert_not_called()

    def arc_job(self, closure="sector"):
        arc = {
            "center": xy(2, 3),
            "radius": 10,
            "start_deg": 0,
            "end_deg": 90,
            "closure": closure,
        }
        return {
            "op": "extrude",
            "arc": arc,
            "offset": 0,
            "distance": 5,
            "reverse": False,
        }

    def test_arc_limits(self):
        for field, value in [
            ("end_deg", 360),
            ("end_deg", -10),
            ("end_deg", 0.01),
            ("start_deg", float("nan")),
            ("radius", 0),
            ("closure", "open"),
        ]:
            job = self.arc_job("chord")
            job["arc"][field] = value
            with self.assertRaises(ValueError):
                tj.stage(job)
        with self.assertRaises(ValueError):
            tj.stage({**self.arc_job(), "circles": []})
        self.assertFalse(tj.ticket().exists())

    def test_arc_shapes(self):
        import math

        for closure, count, area in [
            ("sector", 2, 25 * math.pi),
            ("chord", 1, 25 * math.pi - 50),
        ]:
            job = self.arc_job(closure)
            self.assertAlmostEqual(tj.arc_profile(job["arc"])[-1], area)
            self.part.Bodies = []
            self.part.Curves.reset_mock()
            self.part.Sections.reset_mock()
            tj.stage(job)
            with patch.object(tj, "load_component") as ops:
                ops.return_value.measure.return_value = {
                    "volume_mm3": area * 5, "bounds_mm": [0, 0, 0, 10, 10, 5]
                }
                self.assertTrue(self.execute())
            self.assertEqual(self.part.Curves.CreateLine.call_count, count)
            self.part.Curves.CreateArc.assert_called_once()
            self.assertAlmostEqual(
                self.part.Curves.CreateArc.call_args.args[-1], math.pi / 2
            )
            self.assertEqual(
                len(self.part.ScRuleFactory.CreateRuleCurveDumb.call_args.args[0]),
                count + 1,
            )
            self.part.Sections.CreateSection.return_value.AddToSection.assert_called_once()

    def test_arc_wrong_volume(self):
        tj.stage(self.arc_job())
        with patch.object(tj, "load_component") as ops:
            ops.return_value.measure.return_value = {"volume_mm3": 1}
            with self.assertRaises(RuntimeError):
                self.execute()
        self.session.UndoToMark.assert_called_once()

    def test_preview_undo_once(self):
        key = tj.stage(self.job)["task_id"]
        self.assertFalse(
            tj.run(self.nx, self.session, lambda _: True, lambda k: k == key)
        )
        self.session.UndoToMark.assert_called_once_with(
            self.session.SetUndoMark.return_value, None
        )
        self.assertEqual(tj.task_status(key)["state"], "rolled_back")

    def test_preview_keep(self):
        key = tj.stage(self.job)["task_id"]
        self.assertTrue(tj.run(self.nx, self.session, lambda _: True, lambda _: False))
        self.session.UndoToMark.assert_not_called()
        self.assertEqual(tj.task_status(key)["state"], "completed")

    def test_preview_bad_session(self):
        key = tj.stage(self.job)["task_id"]

        def switched(_):
            self.session.Parts.Display.Tag = 2
            return True

        self.assertFalse(tj.run(self.nx, self.session, lambda _: True, switched))
        self.session.UndoToMark.assert_not_called()
        self.assertEqual(tj.task_status(key)["state"], "rollback_uncertain")

    def test_preview_failure_does_not_retry(self):
        key = tj.stage(self.job)["task_id"]
        self.session.UndoToMark.side_effect = RuntimeError("NX error")
        tj.run(self.nx, self.session, lambda _: True, lambda _: True)
        self.session.UndoToMark.assert_called_once()
        self.assertEqual(tj.task_status(key)["state"], "rollback_uncertain")

    def test_preview_unavailable(self):
        key = tj.stage(self.job)["task_id"]
        tj.run(self.nx, self.session, lambda _: True, Mock(side_effect=OSError))
        self.assertEqual(tj.task_status(key)["state"], "review_unavailable")
        self.ex.CommitFeature.assert_called_once()

    def close_task(self, operation="close"):
        from unittest.mock import MagicMock

        tj.workspace().mkdir(exist_ok=True, parents=True)
        path = tj.part_path("saved.prt")
        path.write_bytes(b"part")
        self.part.FullPath = str(path)
        self.part.IsModified = False
        self.part.ComponentAssembly.RootComponent = None
        self.session.Parts = MagicMock(Work=self.part, Display=self.part)
        self.loaded = [self.part]
        self.session.Parts.__iter__.return_value = self.loaded
        self.part.Close.side_effect = lambda *_: self.loaded.clear()
        return tj.stage({"op": operation, "path": "saved.prt"})["task_id"]

    def test_save_close_partial_receipt(self):
        key = self.close_task("save_close")
        self.part.Save.return_value.NumberUnsavedParts = 0
        self.part.Close.side_effect = RuntimeError("part locked")
        with self.assertRaisesRegex(RuntimeError, "locked"):
            self.execute()
        self.part.Save.assert_called_once()
        self.assertEqual(tj.task_status(key), dict(
            task_id=key, state="failed", save_completed=True,
            close_verified=False, manual_review=True,
        ))

    def test_save_close_unsaved(self):
        key = self.close_task("save_close")
        self.part.Save.return_value.NumberUnsavedParts = 1
        with self.assertRaisesRegex(RuntimeError, "not saved"):
            self.execute()
        self.part.Close.assert_not_called()
        self.assertNotIn("save_completed", tj.task_status(key))

    def test_save_close_modified_after_save(self):
        key = self.close_task("save_close")
        self.part.Save.return_value.NumberUnsavedParts = 0
        self.part.IsModified = True
        with self.assertRaises(ValueError):
            self.execute()
        self.part.Close.assert_not_called()
        self.assertTrue(tj.task_status(key)["save_completed"])

    def test_save_close_refuses_second_part(self):
        self.close_task("save_close")
        self.loaded.append(SimpleNamespace(Tag=9))
        with self.assertRaises(ValueError):
            self.execute()
        self.part.Save.assert_not_called()
        self.part.Close.assert_not_called()

    def test_save_close_rejects_cancel(self):
        key = self.close_task("save_close")
        self.assertFalse(self.execute(lambda _: False))
        self.assertEqual(tj.task_status(key)["state"], "cancelled")
        self.part.Save.assert_not_called()
        self.part.Close.assert_not_called()

    def test_work_identity_changed_after_review(self):
        key = self.close_task("save_close")
        data = json.loads(tj.ticket().read_bytes())
        data["bound_work"] = dict(
            id=[os.getpid(), "1"], name="saved.prt",
            binding=tj.file_binding(dict(op="save", path="saved.prt"))
        )
        tj.ticket().write_text(json.dumps(data), encoding="utf8")
        def change(_):
            data = self.part
            data.FullPath = str(tj.part_path("other.prt"))
            return True
        self.rejected_file(key, change)

    def test_prior_process_binding_rejected(self):
        key = self.close_task("save_close")
        data = json.loads(tj.ticket().read_bytes())
        data["bound_work"] = dict(
            id=[os.getpid() + 1, "1"], name="saved.prt",
            binding=tj.file_binding(dict(op="save", path="saved.prt"))
        )
        tj.ticket().write_text(json.dumps(data), encoding="utf8")
        approve = Mock(return_value=True)
        self.rejected_file(key, approve)
        approve.assert_not_called()

    def test_preview_rejects_close_without_consuming(self):
        key = self.close_task()
        with self.assertRaises(ValueError):
            tj.run(self.nx, self.session, lambda _: True, lambda _: True)
        self.assertEqual(tj.task_status(key)["state"], "pending_manual_review")
        self.assertTrue(self.execute())
        self.part.Close.assert_called_once()
        self.part.Save.assert_not_called()

    def test_close_edited_after_confirmation(self):
        self.close_task()

        def edit(_):
            self.part.IsModified = True
            return True

        with self.assertRaises(ValueError):
            self.execute(edit)
        self.part.Close.assert_not_called()

    def test_close_with_other_parts(self):
        self.close_task()
        self.loaded.append(SimpleNamespace(Tag=2))
        with self.assertRaises(ValueError):
            self.execute()
        self.part.Close.assert_not_called()

    def rejected_file(self, key, approve):
        with self.assertRaises(ValueError):
            self.execute(approve)
        self.assertEqual(tj.task_status(key)["state"], "failed")
        self.assertFalse(tj.ticket().exists())
        self.part.Save.assert_not_called()
        self.part.Close.assert_not_called()
        self.session.Parts.NewDisplay.assert_not_called()
        self.session.Parts.OpenBaseDisplay.assert_not_called()

    def test_file_binding_replaced_before_open_review(self):
        tj.workspace().mkdir(parents=True)
        path = tj.part_path("input.prt")
        path.write_bytes(b"same bytes")
        stamp = path.stat()
        key = tj.stage({"op": "open", "path": path.name})["task_id"]
        replacement = path.with_name("replacement.prt")
        replacement.write_bytes(path.read_bytes())
        os.utime(replacement, ns=(stamp.st_atime_ns, stamp.st_mtime_ns))
        replacement.replace(path)
        self.assertEqual(path.stat().st_mtime_ns, stamp.st_mtime_ns)
        self.assertNotEqual(path.stat().st_ino, stamp.st_ino)
        approve = Mock(return_value=True)
        self.rejected_file(key, approve)
        approve.assert_not_called()

    def test_file_binding_close_content_changed_during_review(self):
        key = self.close_task()
        path = Path(self.part.FullPath)
        stamp = path.stat()

        def change(_):
            path.write_bytes(b"edit")
            os.utime(path, ns=(stamp.st_atime_ns, stamp.st_mtime_ns))
            self.assertEqual(path.stat().st_size, stamp.st_size)
            self.assertEqual(path.stat().st_mtime_ns, stamp.st_mtime_ns)
            return True

        approve = Mock(side_effect=change)
        self.rejected_file(key, approve)
        approve.assert_called_once()
        self.assertEqual(path.read_bytes(), b"edit")

    def test_file_binding_save_target_disappeared(self):
        tj.workspace().mkdir(parents=True)
        path = tj.part_path("save.prt")
        path.write_bytes(b"part")
        self.part.FullPath = str(path)
        key = tj.stage({"op": "save", "path": path.name})["task_id"]

        def change(_):
            path.rename(path.with_name("moved.prt"))
            return True

        approve = Mock(side_effect=change)
        self.rejected_file(key, approve)
        approve.assert_called_once()
        self.assertFalse(path.exists())

    def test_file_binding_new_destination_appears(self):
        tj.workspace().mkdir(parents=True)
        path = tj.part_path("new.prt")
        self.assertFalse(path.exists())
        key = tj.stage({"op": "new", "path": path.name})["task_id"]

        def change(_):
            path.write_bytes(b"other")
            return True

        approve = Mock(side_effect=change)
        self.rejected_file(key, approve)
        approve.assert_called_once()
        self.assertEqual(path.read_bytes(), b"other")

    def test_file_binding_missing_in_old_ticket(self):
        key = self.close_task()
        ticket = json.loads(tj.ticket().read_bytes())
        del ticket["file_binding"]
        tj.ticket().write_text(json.dumps(ticket), encoding="utf8")
        approve = Mock(return_value=True)
        self.rejected_file(key, approve)
        approve.assert_not_called()

    def test_file_binding_cancel_does_not_execute(self):
        key = self.close_task()
        self.assertIn("file_binding", json.loads(tj.ticket().read_bytes()))
        self.assertFalse(self.execute(lambda _: False))
        self.assertEqual(tj.task_status(key)["state"], "cancelled")
        self.assertFalse(tj.ticket().exists())
        self.part.Close.assert_not_called()
        self.part.Save.assert_not_called()
