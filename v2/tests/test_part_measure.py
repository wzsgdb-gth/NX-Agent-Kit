"""Read-only single-part entry point. All NX interactions mocked."""
import importlib.util
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

V2 = Path(__file__).resolve().parents[1]


def module(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


measure = module("part_measure", V2 / "measure.py")


def load_tests(loader, tests, pattern):
    source = V2.parent / "tools/preview7/test_solid_values.py"
    suite = loader.loadTestsFromModule(module("metric_values_tests", source))
    if not suite.countTestCases():
        raise RuntimeError("missing selection tests")
    tests.addTests(suite)
    return tests


class PartMeasurement(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory())).resolve()
        self.part = self.root / "测试.prt"
        self.part.write_bytes(b"part")
        self.identity = measure._snapshot(self.part)
        self.report = dict(count=0, bodies=[])
        self.row = dict(runner_present=True, root=str(self.root), version="1", fingerprint="a"*64)
        self.choose = self.enterContext(patch.object(measure.local_check, "choose", return_value=self.row))
        self.worker = self.enterContext(patch.object(measure.solid_capture, "capture",
                                                   return_value=(self.identity, self.report)))
        self.enterContext(patch("subprocess.Popen", side_effect=AssertionError("offline only")))

    def test_only_selected_copy(self):
        row, identity, report = measure.capture(None, self.part, self.identity[-1].upper())
        self.worker.assert_called_once_with(self.root, self.part)
        self.assertEqual(self.choose.call_count, 2)
        self.assertEqual(row, self.row)
        self.assertEqual(measure.query(self.part, identity, report, {}), self.report)
        with self.assertRaises(ValueError):
            measure.query(self.part, identity, report, {"part":"other.prt"})
        self.part.write_bytes(b"changed")
        with self.assertRaises(ValueError):
            measure.query(self.part, identity, report, {})
        self.worker.assert_called_once()

    def test_pin_and_runner(self):
        for expected in ("", "0"*64, "abc"):
            with self.assertRaises(ValueError):
                measure.capture(None, self.part, expected)
        self.choose.assert_not_called()
        self.row["runner_present"] = False
        with self.assertRaises(ValueError):
            measure.capture(None, self.part)
        self.worker.assert_not_called()

    def test_installation_change(self):
        self.choose.side_effect = [self.row, dict(self.row, fingerprint="f"*64)]
        with self.assertRaises(ValueError):
            measure.capture(self.root, self.part)
        self.worker.assert_called_once()

    def test_part_change(self):
        def change(root, part):
            part.write_bytes(b"other")
            return self.identity, self.report
        self.worker.side_effect = change
        with self.assertRaises(ValueError):
            measure.capture(None, self.part)
        self.worker.assert_called_once()
