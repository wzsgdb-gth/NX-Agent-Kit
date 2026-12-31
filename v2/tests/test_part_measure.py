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

    def setup_compare(self):
        other = self.root / "second"
        other.mkdir()
        self.second = dict(self.row, root=str(other), version="2", fingerprint="b"*64)
        self.choose.side_effect = lambda root: self.second if root == other else self.row
        self.runner = self.enterContext(patch.object(measure.runner_path, "select"))
        return other

    def test_two_installations(self):
        other = self.setup_compare()
        body = dict(name="secret", faces=3, edges=2, tag="12", solid=True,
                    volume_mm3=50, area_mm2=20, mass_kg=0.1)
        self.report.update(count=1, bodies=[body])
        for version, scope in (("2", "different_versions"), ("1", "different_installations_same_version")):
            self.second["version"] = version
            result = measure.compare_saved(self.root, self.part, other_root=other)
            self.assertEqual(result["scope"], scope)
            self.assertEqual(result["status"], "matched")
            self.assertFalse(result["cutover_allowed"])
            self.assertNotIn("secret", str(result))
            self.assertNotIn("root", str(result))
            self.assertEqual([call.args[0] for call in self.worker.call_args_list], [self.root, other])
            self.worker.reset_mock()
        self.worker.side_effect = [(self.identity, self.report), (self.identity, dict(count=0, bodies=[]))]
        self.assertEqual(measure.compare_saved(self.root, self.part, other_root=other)["status"], "different")

    def test_repeat_empty_is_inconclusive(self):
        self.setup_compare()
        result = measure.compare_saved(None, self.part, repeat=True)
        self.assertEqual(result["scope"], "repeat")
        self.assertEqual(result["status"], "empty")
        self.assertEqual(self.worker.call_count, 2)

    def test_preflight_both(self):
        other = self.setup_compare()
        for kwargs in ({}, dict(other_root=self.root), dict(other_root=other, repeat=True),
                       dict(sha256="0"*64, repeat=True)):
            with self.assertRaises(ValueError):
                measure.compare_saved(self.root, self.part, **kwargs)
        with self.assertRaises(ValueError):
            measure.compare_saved(None, self.part, other_root=other)
        self.runner.side_effect = [True, ValueError()]
        with self.assertRaises(ValueError):
            measure.compare_saved(self.root, self.part, other_root=other)
        self.worker.assert_not_called()

    def test_no_retry_or_second_run_on_failure(self):
        other = self.setup_compare()
        self.worker.side_effect = ValueError("failed")
        with self.assertRaises(ValueError):
            measure.compare_saved(self.root, self.part, other_root=other)
        self.worker.assert_called_once()

    def test_change_between_runs(self):
        other = self.setup_compare()
        def change(root):
            if root == other and self.worker.called:
                self.part.write_bytes(b"changed")
            return self.second if root == other else self.row
        self.choose.side_effect = change
        with self.assertRaises(ValueError):
            measure.compare_saved(self.root, self.part, other_root=other)
        self.worker.assert_called_once()

    def test_recheck_first_installation_after_second(self):
        other = self.setup_compare()
        def choose(root):
            if root == other:
                return self.second
            return dict(self.row, version="changed") if self.worker.call_count == 2 else self.row
        self.choose.side_effect = choose
        with self.assertRaises(ValueError):
            measure.compare_saved(self.root, self.part, other_root=other)
        self.assertEqual(self.worker.call_count, 2)
