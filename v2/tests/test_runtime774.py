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

    def test_complete_managed_catalog(self):
        from typing import get_args
        from background import Shape
        import edit703
        self.assertCountEqual((*runtime.CSHARP_SHAPES, "surface_patch", "face_offset", "heal_hole", "surface_thicken", "surface_trim", "surface_sew"), get_args(Shape))
        self.assertCountEqual(runtime.MANAGED_NATIVE, edit703.KINDS)
        self.assertCountEqual(runtime._BY_SHAPE, set(get_args(Shape)) - {"native_edit", "surface_patch", "face_offset", "heal_hole", "surface_thicken", "surface_trim", "surface_sew"})
        self.assertEqual(sum(map(len, runtime._JOURNALS.values())), len(runtime._BY_SHAPE))
        self.assertEqual(runtime._installed(), (list(runtime.CSHARP_SHAPES), list(runtime.MANAGED_NATIVE), []))
        with self.assertRaises(ValueError):
            runtime.journal_for("../Box774.cs")

    def test_damaged_journal_is_localized(self):
        self.managed(self.bin)
        (self.bin / "python36.dll").touch()
        package = self.root / "package"
        package.mkdir()
        for name in runtime._JOURNALS:
            if name != "Pulley774.cs":
                (package / name).write_bytes(b"" if name == "Bearing774.cs" else b"fixture")
        with patch.object(runtime, "__file__", str(package / "runtime774.py")):
            report = runtime.select(self.root, "keyed_pulley")
            self.assertEqual(report["reason"], "journal_unavailable")
            self.assertEqual(report["next_action"], "restore_verified_package")
            self.assertIsNone(report["channel"])
            self.assertCountEqual(report["unavailable_journals"], ["Pulley774.cs", "Bearing774.cs"])
            for key in ("vpulley", "keyed_pulley", "native_bearing"):
                self.assertNotIn(key, report["supported_shapes"])
            self.assertNotIn("native_bearing", report["csharp_limits"]["native_edit"]["kinds"])
            self.assertEqual(runtime.select(self.root, "native_nodes")["channel"], "csharp")
            (package / "Box774.cs").unlink()
            self.assertEqual(runtime.select(self.root, "arc_extrude")["channel"], "python")
            for name in ("Native774.cs", "Pattern774.cs", "Sketch774.cs"):
                (package / name).unlink()
            self.assertEqual(runtime.select(self.root, "native_edit")["reason"], "journal_unavailable")

    def test_python_only_shapes_never_claim_managed_support(self):
        from typing import get_args
        from background import Shape, _channel
        self.assertCountEqual(runtime.PYTHON_ONLY_SHAPES, set(get_args(Shape)) - set(runtime.CSHARP_SHAPES))
        self.managed(self.bin)
        # A managed runtime can handle other shapes, but not these six.
        for version in (None, "35", "36", "37", "312"):
            if version:
                dll = self.bin / ("python" + version + ".dll")
                dll.touch()
            self.assertTrue(runtime.detect(self.root)["csharp_candidate"])
            for shape in runtime.PYTHON_ONLY_SHAPES:
                with self.subTest(version=version, shape=shape):
                    result = runtime.select(self.root, shape)
                    self.assertFalse(result["csharp_candidate"])
                    self.assertIn("box", result["csharp_shapes"])
                    self.assertFalse(result["execution_verified"] or result["nx_started"])
                    with self.assertRaises(ValueError):
                        _channel(self.root, shape, "csharp")
                    if version in ("37", "312"):
                        self.assertTrue(result["python_candidate"])
                        self.assertEqual(_channel(self.root, shape), "python")
                        self.assertEqual(_channel(self.root, shape, "python"), "python")
                    else:
                        self.assertFalse(result["python_candidate"])
                        self.assertIsNone(result["channel"])
                        self.assertEqual(result["reason"], "python_version_required" if not version
                                         else "unsupported_embedded_python")
                        for engine in ("auto", "python"):
                            with self.assertRaises(ValueError):
                                _channel(self.root, shape, engine)
            if version:
                dll.unlink()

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
            expected = "python" if name == "python36.dll" else None
            self.assertEqual(runtime.select(self.root, "flange")["channel"], expected)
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
        self.assertEqual(runtime.select(self.root, "native_edit")["channel"], "csharp")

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
        self.assertEqual(runtime.select(self.root, "native_edit")["channel"], "csharp")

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

    def versioned(self):
        versions = {"NXOpen.Utilities.dll": "12.0.0.0", "NXOpen.dll": "12.0.0.0",
                    "python35.dll": "3.5.250.1000", "python37.dll": "3.7.100.1000"}
        self.enterContext(patch.object(runtime.dc_mcp, "_build",
                                       side_effect=lambda path: versions.get(path.name, "12.0.2.9")))
        return versions

    def test_nx_12029_python_365(self):
        self.versioned()["python36.dll"] = "3.6.5150.1013"
        (self.bin / "python36.dll").touch()
        (self.bin / "NXOpen.pyd").touch()
        decision = runtime.select(self.root, "flange")
        self.assertEqual(decision["runner_build"], "12.0.2.9")
        self.assertEqual(decision["embedded_python"], "3.6")
        self.assertEqual(decision["channel"], "python")
        self.managed(self.bin)
        self.assertEqual(runtime.select(self.root, "flange")["channel"], "csharp")
        for shape in ("compound", "parametric", *runtime.MANAGED_NATIVE, "native_edit"):
            chosen = runtime.select(self.root, shape)
            self.assertEqual(chosen["channel"], "csharp")
            self.assertFalse(chosen["python_candidate"])
        self.assertEqual(chosen["csharp_limits"]["compound"]["solids"], ["box", "cylinder", "cone", "sphere"])
        self.assertEqual(chosen["csharp_limits"]["parametric"]["cuts"], ["hole", "grid", "circle"])
        self.assertEqual(runtime.select(self.root, "native_edit")["channel"], "csharp")

    @staticmethod
    def header(code):
        # Synthetic header only. The detector never loads or runs this image.
        return (b"MZ" + bytes(58) + (64).to_bytes(4, "little") + b"PE\x00\x00"
                + code.to_bytes(2, "little"))

    def test_nx12_native_machine_and_interpreter_build_evidence(self):
        self.versioned()["python36.dll"] = "3.6.5150.1013"
        for name in ("python36.dll", "NXOpen.pyd", "run_journal.exe"):
            (self.bin / name).write_bytes(self.header(0x8664))
        report = runtime.select(self.root, "extrude")
        self.assertEqual(report["architecture_state"], "matched")
        self.assertEqual(report["python_builds"], ["3.6.5150.1013"])
        self.assertEqual(report["routing_state"], "static_candidate")
        self.assertEqual(len(report["python_shapes"]), 12)
        self.assertNotIn("compound", report["python_shapes"])
        self.assertNotIn(str(self.root), json.dumps(report))
        self.assertFalse(report["execution_verified"])
        self.assertFalse(report["license_checked"])
        self.assertEqual(runtime.select(self.root, "compound")["routing_state"], "blocked")
        self.managed(self.bin)
        report = runtime.select(self.root, "compound")
        self.assertEqual(report["channel"], "csharp")
        self.assertNotIn("compound", report["python_shapes"])
        self.assertEqual(report["csharp_limits"]["compound"]["first_profiles"], ["extrude", "revolve"])
        for shape in ("compound", "parametric"):
            limits = report["csharp_limits"][shape]
            self.assertEqual(limits["initial_or_boolean_profiles"], ["prism", "arc_extrude"])
            self.assertIn("freeform", limits["first_only"])
            self.assertEqual(limits["csharp_only_steps"], ["prism", "arc_extrude", "freeform"])

    def test_architecture_conflict_stops_all_channels(self):
        self.versioned()["python36.dll"] = "3.6.5150.1013"
        self.managed(self.bin)
        binaries = ("python36.dll", "NXOpen.pyd", "run_journal.exe")
        for different in binaries:
            for name in binaries:
                (self.bin / name).write_bytes(self.header(0x14C if name == different else 0x8664))
            report = runtime.select(self.root, "native_hub")
            self.assertEqual(report["routing_state"], "conflict")
            self.assertEqual(report["reason"], "architecture_conflict")
            self.assertIsNone(report["channel"])
            self.assertEqual(report["csharp_shapes"], [])
            self.assertFalse(report["python_candidate"])

    def test_unknown_machine_is_not_a_matching_architecture(self):
        self.versioned()["python36.dll"] = "3.6.5150.1013"
        (self.bin / "run_journal.exe").write_bytes(self.header(0x8664))
        (self.bin / "NXOpen.pyd").write_bytes(self.header(0x8664))
        for invalid in (b"", b"MZ" + bytes(58) + bytes([255]) * 4, self.header(0)):
            (self.bin / "python36.dll").write_bytes(invalid)
            report = runtime.select(self.root)
            self.assertEqual(report["architecture_state"], "unverified")
            self.assertEqual(report["routing_state"], "unverified")
            self.assertFalse(report["execution_verified"])

    def test_old_ugii_only_layout(self):
        self.versioned()
        self.bin.rename(self.root / "UGII")
        ugii = self.root / "UGII"
        package = ugii / "python"
        package.mkdir()
        (package / "python35.dll").touch()
        (ugii / "NXOpen.pyd").touch()
        result = runtime.select(self.root, "sphere")
        self.assertEqual(result["channel"], "python")
        self.assertTrue(result["legacy_python"])
        self.assertEqual(result["runner_layout"], "UGII")
        self.assertEqual(result["python_module"], "UGII/NXOpen.pyd")
        self.assertEqual(result["python_evidence"], ["UGII/python/python35.dll"])
        self.assertIsNone(runtime.select(self.root, "flange")["channel"])
        self.managed(ugii)
        for shape in ("tube", "shaft", "plate", "flange"):
            result = runtime.select(self.root, shape)
            self.assertEqual(result["managed_layout"], "UGII/managed")
            self.assertEqual(result["channel"], "csharp")
            self.assertNotIn(str(self.root), json.dumps(result))

    def test_nested_duplicate_and_conflicting_dll(self):
        versions = self.versioned()
        (self.bin / "python37.dll").touch()
        folder = self.bin / "python"
        folder.mkdir()
        (folder / "python37.dll").touch()
        (folder / "NXOpen.pyd").touch()
        report = runtime.select(self.root)
        self.assertEqual(report["channel"], "python")
        self.assertEqual(len(report["python_evidence"]), 2)
        self.assertEqual(report["python_module_build"], report["runner_build"])
        self.managed(self.bin)
        (folder / "python35.dll").touch()
        self.assertEqual(runtime.select(self.root)["reason"], "ambiguous_python")
        (folder / "python35.dll").unlink()
        versions["python37.dll"] = "3.5.250.1000"
        self.assertEqual(runtime.select(self.root)["reason"], "ambiguous_python")

    def test_missing_python_or_binding_requires_managed_on_versioned_runner(self):
        self.versioned()
        self.assertEqual(runtime.select(self.root)["reason"], "missing_python_dll")
        self.managed(self.bin)
        for case in ("missing_python_dll", "missing_python_nxopen"):
            if case == "missing_python_nxopen":
                (self.bin / "python37.dll").touch()
            with self.subTest(case=case):
                result = runtime.select(self.root, "flange")
                self.assertEqual(result["channel"], "csharp")
                self.assertEqual(result["reason"], "managed_without_python")
                self.assertEqual(result["supported_shapes"], list(runtime.CSHARP_SHAPES))
                self.assertEqual(runtime.select(self.root, "native_bearing")["channel"], "csharp")
                result = runtime.select(self.root, "unknown_recipe")
                self.assertIsNone(result["channel"])
                self.assertEqual(result["reason"], case)
        (self.bin / "NXOpen.pyd").touch()
        self.assertEqual(runtime.select(self.root, "flange")["channel"], "python")

    def test_conflicting_module_cannot_trigger_managed_fallback(self):
        versions = self.versioned()
        self.managed(self.bin)
        (self.bin / "python35.dll").touch()
        (self.bin / "NXOpen.pyd").touch()
        versions["NXOpen.pyd"] = "1872.1500.0.0"
        result = runtime.select(self.root)
        self.assertEqual(result["reason"], "nxopen_build_mismatch")
        self.assertFalse(result["csharp_candidate"])
        self.assertIsNone(result["channel"])
        (self.bin / "python").mkdir()
        (self.bin / "python/NXOpen.pyd").touch()
        result = runtime.select(self.root)
        self.assertEqual(result["reason"], "nxopen_ambiguous")
        self.assertIsNone(result["channel"])

    def test_managed_refs_must_match_runner(self):
        versions = self.versioned()
        folder = self.managed(self.bin)
        self.managed(self.root / "UGII")
        for ref in ("NXOpen.dll", "NXOpen.UF.dll", "NXOpen.Utilities.dll"):
            with self.subTest(ref=ref):
                previous = versions.get(ref, "12.0.2.9")
                versions[ref] = "2612.1700.0.0"
                result = runtime.select(self.root)
                self.assertEqual(result["managed_state"], "build_mismatch")
                self.assertEqual(result["csharp_shapes"], [])
                self.assertIsNone(result["channel"])
                versions[ref] = previous
        (folder / "NXOpen.dll").unlink()
        (folder / "NXOpen.dll").mkdir()
        result = runtime.select(self.root)
        self.assertEqual(result["managed_state"], "unsafe_or_unreadable")
        self.assertIsNone(result["channel"])

    def test_cli_reports_stop_without_local_paths(self):
        (self.bin / "python34.dll").touch()
        stream = io.StringIO()
        with patch.object(sys, "argv", ["runtime774.py", "--root", str(self.root)]), \
                contextlib.redirect_stdout(stream):
            self.assertEqual(runtime.main(), 2)
        self.assertEqual(json.loads(stream.getvalue())["embedded_python"], "3.4")
        self.assertNotIn(str(self.root), stream.getvalue())
