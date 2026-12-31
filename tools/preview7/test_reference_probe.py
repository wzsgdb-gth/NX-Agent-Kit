"""Run the real V1 definitions with in-memory part objects, outside NX."""
import os
from pathlib import Path
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

HERE = Path(__file__).resolve().parent
if __package__:
    from . import reference_probe
else:
    sys.path.insert(0, str(HERE))
    import reference_probe


def body(tag, solid=True):
    return SimpleNamespace(Tag=tag, Name="", IsSolidBody=solid, GetFaces=lambda: [1, 2],
                           GetEdges=lambda: [1, 2, 3])


def props(volume, area, mass):
    return SimpleNamespace(Volume=volume, Area=area, Mass=mass)


class ReferenceProbe(unittest.TestCase):
    def setUp(self):
        root = os.environ.get("NXAK_V1_ROOT", str(HERE.parents[1]))
        context = patch.dict(os.environ, NXAK_V1_ROOT=root)
        context.start()
        self.addCleanup(context.stop)
        self.measure = Mock()
        self.units = Mock(return_value="kg")
        self.part = SimpleNamespace(Bodies=[], UnitCollection=SimpleNamespace(FindObject=self.units),
                                    MeasureManager=SimpleNamespace(NewMassProperties=self.measure))

    def run_probe(self):
        return reference_probe.probe(self.part, object())

    def test_empty(self):
        self.assertEqual(self.run_probe(), {"count": 0, "bodies": []})
        self.measure.assert_not_called()

    def test_single_preserves_raw_fields(self):
        self.part.Bodies = [body(42)]
        self.measure.return_value = props(123.45678, 99.99887, 0.0001234)
        self.assertEqual(self.run_probe(), {"count": 1, "bodies": [
            {"tag": "42", "name": "", "solid": True, "faces": 2, "edges": 3,
             "volume_mm3": 123.457, "area_mm2": 99.999, "mass_kg": 0.000123}]})
        self.units.assert_called_once_with("Kilogram")
        self.measure.assert_called_once_with(["kg"], 0.99, self.part.Bodies)

    def test_zero_total_excludes_sheets_and_errors(self):
        self.part.Bodies = [body(1), body(2), body(3, False), body(4)]
        self.measure.side_effect = [props(1, 2, 3), props(10, 20, 30), props(100, 200, 300),
                                    ValueError("measurement failed"), props(0, 0, 0)]
        result = self.run_probe()
        self.assertEqual(result["count"], 4)
        self.assertEqual(result["bodies"][3]["measure_error"], "measurement failed")
        total = result["total"]
        self.assertEqual((total["volume_mm3"], total["area_mm2"], total["mass_kg"]), (11, 22, 33))
        self.assertEqual((total["bodies_counted"], total["sheets_excluded"]), (2, 1))
        self.assertIn("note", total)

    def test_existing_nonzero_total_kept(self):
        self.part.Bodies = [body(1), body(2)]
        self.measure.side_effect = [props(3, 2, 1), props(4, 2, 2), props(5, 3, 2)]
        self.assertEqual(self.run_probe()["total"], {"volume_mm3": 5, "area_mm2": 3, "mass_kg": 2})

    def test_no_implicit_open_or_root(self):
        with self.assertRaises(ValueError):
            reference_probe.probe(None, object())
        for invalid in ("", "relative"):
            with patch.dict(os.environ, NXAK_V1_ROOT=invalid), self.assertRaises(ValueError):
                self.run_probe()
        self.measure.assert_not_called()


if __name__ == "__main__":
    unittest.main()
