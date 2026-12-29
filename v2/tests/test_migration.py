import ast
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace as NS
from unittest import TestCase
from unittest.mock import Mock

from box_journal import apply_box, dimensions
from nxak2_journal import inspect_session
from planning import nx_roller_conveyor_plan, nx_sorting_cycle_plan


class Migration(TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name) / "request.json"
        self.path.write_text('{"l":100,"w":60,"h":20}', encoding="utf8")
        self.nx = Mock()
        self.session = Mock()
        self.part = self.session.Parts.Work
        self.part.Bodies = []
        self.part.PartUnits = self.nx.BasePart.Units.Millimeters
        self.builder = self.part.Features.CreateBlockFeatureBuilder.return_value
        self.builder.CommitFeature.side_effect = lambda: self.part.Bodies.append(1)

    def test_cancel(self):
        self.assertFalse(apply_box(self.nx, self.session, self.path, lambda _: False))
        self.session.SetUndoMark.assert_not_called()
        self.assertFalse(self.path.exists())

    def test_success(self):
        self.assertTrue(apply_box(self.nx, self.session, self.path, lambda _: True))
        self.builder.SetOriginAndLengths.assert_called_once_with(
            self.nx.Point3d.return_value, "100", "60", "20"
        )
        self.builder.Destroy.assert_called_once()
        self.session.UndoToMark.assert_not_called()
        self.assertFalse(self.path.exists())

    def test_rollback(self):
        self.builder.CommitFeature.side_effect = RuntimeError
        with self.assertRaises(RuntimeError):
            apply_box(self.nx, self.session, self.path, lambda _: True)
        self.builder.Destroy.assert_called_once()
        self.session.UndoToMark.assert_called_once()

    def test_unsafe_part(self):
        self.part.Bodies = [1]
        with self.assertRaises(ValueError):
            apply_box(self.nx, self.session, self.path, lambda _: True)
        self.part.Bodies = []
        self.part.PartUnits = "inch"
        with self.assertRaises(ValueError):
            apply_box(self.nx, self.session, self.path, lambda _: True)
        self.session.SetUndoMark.assert_not_called()

    def test_dimensions(self):
        for x in (False, 0, -1, float("nan"), float("inf"), "1+2"):
            with self.assertRaises(ValueError):
                dimensions({"l": x, "w": 1, "h": 1})
        with self.assertRaises(ValueError):
            dimensions({"l": 1, "w": 1, "h": 1, "script": ""})

    def test_journal_syntax(self):
        src = Path(__file__).resolve().parents[1] / "box_journal.py"
        ast.parse(src.read_text(encoding="utf8"), feature_version=(3, 7))

    def test_limit_and_unavailable(self):
        self.part.Tag = 1
        self.part.Features = [NS(Tag=1, Name="实体" * 80)] * 51
        report = inspect_session(self.session, "nx_feature_health")
        self.assertEqual(report["status"], "partial")
        self.assertEqual(len(report["objects"]), 50)
        self.assertIsNone(report["objects"][0]["errors"])
        self.session.Parts.Work = None
        self.assertFalse(
            any(
                inspect_session(self.session, "nx_toolbox")[
                    "collections_present"
                ].values()
            )
        )
        with self.assertRaises(RuntimeError):
            inspect_session(self.session, "nx_list_bodies")

    def test_pusher(self):
        self.assertFalse(nx_sorting_cycle_plan(gap_mm=0)["feasible"])
        self.assertFalse(nx_sorting_cycle_plan(sensor_distance_mm=0)["feasible"])
        self.assertAlmostEqual(nx_sorting_cycle_plan()["targets"][0]["command_s"], 1.85)
        with self.assertRaises(ValueError):
            nx_sorting_cycle_plan(package_count=101)

    def test_transmission(self):
        data = nx_roller_conveyor_plan(transmission="crossed_belt")
        self.assertAlmostEqual(data["motor_rpm"], -10 * data["roller_rpm"])
        with self.assertRaises(ValueError):
            nx_roller_conveyor_plan(roller_diameter_mm=0)

    def test_inventory(self):
        doc = Path(__file__).resolve().parents[1] / "MIGRATION.md"
        names = [
            line.split(chr(96))[1]
            for line in doc.read_text(encoding="utf8").splitlines()
            if line.startswith("| " + chr(96))
        ]
        self.assertEqual(len(names), 133)
        self.assertEqual(len(set(names)), 133)
        self.assertEqual(sum(n.startswith("nx_") for n in names), 126)
