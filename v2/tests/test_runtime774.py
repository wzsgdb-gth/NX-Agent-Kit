import contextlib
import io
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

import runtime774 as runtime


class RuntimeRouting(TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory())).resolve() / "NX"
        self.bin = self.root / "NXBIN"
        self.bin.mkdir(parents=True)
        (self.bin / "run_journal.exe").touch()
        self.enterContext(patch("subprocess.Popen", side_effect=AssertionError("must not launch")))

    def managed(self, directory):
        folder = directory / "managed"
        folder.mkdir(parents=True)
        for name in ("NXOpen.dll", "NXOpen.Utilities.dll", "NXOpen.UF.dll"):
            (folder / name).touch()
        return folder

    def test_modern_runners_prefer_python(self):
        self.managed(self.bin)
        for filename, version in (("python37.dll", "3.7"), ("PYTHON310.DLL", "3.10"),
                                  ("python312.dll", "3.12")):
            with self.subTest(filename):
                dll = self.bin / filename
                dll.touch()
                report = runtime.select(str(self.root))
                self.assertEqual(report["channel"], "python")
                self.assertEqual(report["supported_shapes"], ["*"])
                self.assertTrue(report["csharp_candidate"])
                self.assertIn("box", report["csharp_shapes"])
                self.assertEqual(report["embedded_python"], version)
                self.assertEqual(report["python_evidence"], ["NXBIN/" + filename])
                self.assertFalse(report["legacy_python"])
                self.assertFalse(report["execution_verified"])
                self.assertFalse(report["retry_allowed"])
                dll.unlink()

    def test_legacy_basic_candidates_and_managed_priority(self):
        for name in ("python35.dll", "python36.dll"):
            dll = self.bin / name
            dll.touch()
            for shape in ("box", "sphere", "cylinder", "cone"):
                route = runtime.select(self.root, shape)
                self.assertEqual(route["channel"], "python")
                self.assertTrue(route["legacy_python"])
                self.assertIn(shape, route["supported_shapes"])
                self.assertFalse(route["execution_verified"])
            self.assertIsNone(runtime.select(self.root, "flange")["channel"])
            dll.unlink()
        (self.bin / "python36.dll").touch()
        self.managed(self.bin)
        for shape in runtime.CSHARP_SHAPES:
            report = runtime.select(self.root, shape)
            self.assertIn(shape, report["csharp_shapes"])
            self.assertEqual(report["channel"], "csharp")
        with patch.object(runtime, "CSHARP_SHAPES", ("box",)):
            report = runtime.select(self.root, "sphere")
            self.assertEqual(report["channel"], "python")
            self.assertTrue(report["legacy_python"])
            self.assertIn("sphere", report["supported_shapes"])
            self.assertNotIn("sphere", report["csharp_shapes"])
        self.assertIsNone(runtime.select(self.root, "native_edit")["channel"])

    def test_no_reference_mixing_or_execution_on_unsupported_python(self):
        (self.bin / "python27.dll").touch()
        first = self.managed(self.bin)
        second = self.managed(self.root / "UGII")
        (first / "NXOpen.UF.dll").unlink()
        (second / "NXOpen.dll").unlink()
        self.assertIsNone(runtime.select(self.root)["channel"])
        (second / "NXOpen.dll").touch()
        report = runtime.select(self.root)
        self.assertEqual(report["channel"], "csharp")
        self.assertEqual(report["supported_shapes"], list(runtime.CSHARP_SHAPES))
        self.assertFalse(report["execution_authorized"])
        self.assertIsNone(runtime.select(self.root, "flange")["channel"])

    def test_unknown_is_not_host_python(self):
        for name in ("python3.dll", "python37_d.dll", "python312.zip", "python37.dll.bak"):
            (self.bin / name).touch()
        report = runtime.select(self.root)
        self.assertEqual(report["external_python"], ".".join(map(str, sys.version_info[:3])))
        self.assertIsNone(report["embedded_python"])
        self.assertFalse(report["execution_verified"])
        self.assertEqual(report["reason"], "python_unverified")
        self.assertEqual(report["supported_shapes"], [])
        self.assertFalse(report["nx_started"])

    def test_unknown_auto_does_not_silently_switch_to_csharp(self):
        self.managed(self.bin)
        report = runtime.select(self.root)
        self.assertEqual(report["channel"], "python")
        self.assertIn("box", report["csharp_shapes"])
        self.assertEqual(report["reason"], "python_unverified")
        self.assertFalse(report["execution_verified"])

    def test_ambiguous_or_invalid_evidence_stops(self):
        self.managed(self.bin)
        (self.bin / "python35.dll").touch()
        (self.bin / "python312.dll").touch()
        report = runtime.select(self.root)
        self.assertEqual(report["python_state"], "ambiguous")
        self.assertIsNone(report["embedded_python"])
        self.assertIsNone(report["channel"])
        self.assertFalse(report["csharp_candidate"])
        self.assertEqual(report["csharp_shapes"], [])
        (self.bin / "python312.dll").unlink()
        (self.bin / "python312.dll").mkdir()
        report = runtime.select(self.root)
        self.assertIsNone(report["channel"])
        self.assertFalse(report["csharp_candidate"])
        self.assertEqual(report["csharp_shapes"], [])

    def test_only_selected_runner_directory(self):
        (self.bin / "python37.dll").touch()
        ugii = self.root / "UGII"
        ugii.mkdir()
        (ugii / "python35.dll").touch()
        (ugii / "run_journal.exe").touch()
        self.assertEqual(runtime.detect(self.root)["embedded_python"], "3.7")
        (self.bin / "run_journal.exe").unlink()
        self.assertEqual(runtime.detect(self.root)["embedded_python"], "3.5")
        (ugii / "run_journal.exe").unlink()
        for root in (self.root, "relative", None):
            self.assertIsNone(runtime.select(root)["channel"])

    def test_cli_reports_stop_without_local_paths(self):
        (self.bin / "python34.dll").touch()
        stream = io.StringIO()
        with patch.object(sys, "argv", ["runtime774.py", "--root", str(self.root)]), \
                contextlib.redirect_stdout(stream):
            self.assertEqual(runtime.main(), 2)
        self.assertEqual(json.loads(stream.getvalue())["embedded_python"], "3.4")
        self.assertNotIn(str(self.root), stream.getvalue())
