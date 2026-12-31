"""Snapshot boundaries. No live service or NX process."""
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch, Mock

import part_inspect as inspection
import solid_journal


class Inspection(TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory())).resolve()
        self.part = self.root / "pair.prt"
        self.part.write_bytes(b"metric")
        row = dict(root=str(self.root), version="test", runner_present=True)
        self.enterContext(patch.object(inspection.measure.local_check, "choose", return_value=row))
        self.body = dict(name="a", tag="88", volume_mm3=12.0, area_mm2=32.0, mass_kg=0.01,
                         faces=6, edges=12, solid=True, bbox_mm=[1, 0, 0, 3, 2, 3],
                         uf_volume_mm3=12.0001, uf_area_mm2=32.0)
        self.report = dict(count=1, bodies=[self.body])
        self.identity = inspection.measure._snapshot(self.part)
        self.run = self.enterContext(patch.object(inspection.solid_capture, "capture",
                                                   return_value=(self.identity, self.report)))

    def snapshot(self):
        return inspection.Snapshot(self.root, self.part, self.identity[-1])

    def test_list_and_check(self):
        snap = self.snapshot()
        self.run.assert_called_once_with(self.root, self.part, inspection=True)
        status = snap.query("nx_snapshot_status", {})
        self.assertFalse(status["live_session"])
        entry = snap.query("nx_list_bodies", {})["objects"][0]
        self.assertEqual(entry["part_id"], status["part_id"])
        self.assertEqual(entry, snap.query("nx_list_bodies", {})["objects"][0])
        result = snap.query("nx_check_body", {"body_id": entry["id"]})
        self.assertEqual(result["size_mm"], [2, 2, 3])
        self.assertEqual(result["volume_mm3"], 12.0001)
        self.assertIsNone(result["volume_matches"])
        self.assertEqual(snap.read()["bodies"], [dict(result, name="a")])
        self.assertNotIn("tag", result)
        self.run.assert_called_once()

    def test_invalid_and_foreign_requests(self):
        first = self.snapshot()
        other = self.snapshot()
        key = first.query("nx_list_bodies", {})["objects"][0]["id"]
        for name, args in [("nx_check_body", {"body_id": key}), ("nx_check_body", {"body_id": "88"}),
                           ("nx_check_body", {}), ("nx_status", {}), ("nx_list_bodies", {"part": "x"})]:
            with self.assertRaises(ValueError):
                other.query(name, args)

    def test_precision_and_range(self):
        for expected, tolerance, matches in [(12.0001, 0, True), (12, 0, False), (12, 0.001, True),
                                             (0, 12.0001, True), (0, 0, False)]:
            self.assertIs(inspection.check(self.body, expected, tolerance)["volume_matches"], matches)
        for bad in (-1, False, "1", float("nan"), float("inf")):
            with self.assertRaises(ValueError):
                inspection.check(self.body, bad)
            with self.assertRaises(ValueError):
                inspection.check(self.body, 12, bad)

    def test_pin_and_stale(self):
        with self.assertRaises(ValueError):
            inspection.Snapshot(self.root, self.part, "0"*64)
        self.run.assert_not_called()
        snap = self.snapshot()
        moved = self.part.rename(self.root / "moved.prt")
        with self.assertRaises(ValueError):
            snap.query("nx_snapshot_status", {})
        moved.rename(self.part)
        with self.assertRaises(ValueError):
            snap.read()
        self.run.assert_called_once()

    def test_zero_bodies(self):
        self.report.update(count=0, bodies=[])
        snap = self.snapshot()
        self.assertEqual(snap.query("nx_list_bodies", {})["objects"], [])
        self.assertEqual(snap.read()["count"], 0)

    def test_invalid_bounding_box_or_uf_disagreement(self):
        for change in (dict(bbox_mm=[1]*6), dict(bbox_mm=[0, 0, 0, 1, 2, float("inf")]),
                       dict(uf_area_mm2=30), dict(uf_volume_mm3=14), dict(uf_volume_mm3=True)):
            self.report["bodies"] = [dict(self.body, **change)]
            with self.assertRaises(ValueError):
                self.snapshot()

    def test_native_units_and_binding(self):
        uf = Mock()
        uf.ModlGeneral.AskBoundingBox.return_value = self.body["bbox_mm"]
        uf.Modeling.AskMassProps3d.return_value = ([0.32, 0.012],)
        part = SimpleNamespace(Bodies=[SimpleNamespace(Tag=88, IsSolidBody=True)])
        solid_journal._inspect(part, uf, self.report)
        self.assertAlmostEqual(self.body["uf_area_mm2"], 32)
        self.assertAlmostEqual(self.body["uf_volume_mm3"], 12)
        part.Bodies[0].Tag = 89
        with self.assertRaises(ValueError):
            solid_journal._inspect(part, uf, self.report)
