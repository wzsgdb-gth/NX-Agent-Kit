# SPDX-License-Identifier: LicenseRef-NXAK-Personal-1.1
"""Offline checks. No compiler invocation, user input, NX installation or credentials."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import csharp_compile776 as csc


class CSharpDiagnostics(unittest.TestCase):
    def test_rejects_directives_file_io_dynamic_and_native(self):
        csc._review(b"using NXOpen; public class J { public static void Run(){ Session.GetSession(); } }")
        for raw in (b"#line 2 \"other\"\nclass J{}", b"[ assembly : KeyFile(\"x\")]",
                    b"using System.IO; class J { void Run(){ File.ReadAllText(\"x\"); }}",
                    b"unsafe class J {}", b"class J {void Run(){ Assembly.Load(null); }}",
                    br"class \u0061 {}", b"[DllImport(\"library\")]"):
            with self.subTest(raw=raw), self.assertRaises(ValueError):
                csc._review(raw)

    def test_review_fails_before_staging(self):
        with (patch.object(csc.iso, "_runtime_problem", return_value=None),
              patch.object(csc.iso, "_module") as launch):
            result = csc.diagnose("unsafe class Test{}")
            launch.assert_not_called()
            self.assertEqual(result["reason"], "source_review")
            self.assertFalse(result["execution_authorized"])

    def test_fixed_options(self):
        args = csc._arguments(Path("framework"), True)
        for arg in ("/noconfig", "/unsafe-", "/target:module", "/debug-", "/nostdlib+"):
            self.assertIn(arg, args)
        self.assertEqual(args[-1], "candidate.cs")
        self.assertEqual(sum(s.startswith("/reference:") for s in args), 5)
        self.assertNotIn("/reference:NXOpen.dll", csc._arguments(Path("framework"), False))

    def test_metadata_set_requires_exact_match(self):
        with (patch.object(csc, "installation", return_value=(Path("path"), "1872.1500")),
              patch.object(csc, "_read", return_value=b"not a trusted assembly"),
              self.assertRaises(ValueError)):
            csc._references("path")

    def test_untrusted_input_never_overrides_bindings(self):
        self.assertEqual(csc._references(None), (None, {}))
        for path in ("relative", "//share/nx", "../redirect"):
            with self.assertRaises(ValueError):
                csc.installation(path)
        with self.assertRaises(TypeError):
            csc.diagnose("class J{}", compiler="untrusted")

    def test_output_guard(self):
        with TemporaryDirectory() as temp, patch.object(csc.iso, "_local", side_effect=lambda p:p):
            root = Path(temp)
            (root / "output").mkdir()
            target = root / "output" / "check.netmodule"
            report = root / "compiler.log"
            report.write_bytes(b"")
            with self.assertRaises(FileNotFoundError):
                csc._diagnostics(0, root)
            target.write_bytes(b"")
            with self.assertRaises(ValueError):
                csc._diagnostics(0, root)
            target.write_bytes(b"synthetic")
            self.assertEqual(csc._diagnostics(0, root)["status"], "compile_valid")
            report.write_bytes(b"unknown issue")
            with self.assertRaises(ValueError):
                csc._diagnostics(0, root)

    def test_allowlisted_errors_only(self):
        with TemporaryDirectory() as temp, patch.object(csc.iso, "_local", side_effect=lambda p:p):
            root = Path(temp)
            report = root / "compiler.log"
            report.write_bytes(b"candidate.cs(101,13): error CS0123: private\n" * 15)
            result = csc._diagnostics(1, root)
            self.assertEqual(result["status"], "compile_error")
            self.assertEqual(len(result["diagnostics"]), 12)
            self.assertEqual(result["diagnostics"][0], dict(code="CS0123", line=101, column=13))
            self.assertNotIn("private", json.dumps(result))
            for raw in (b"error CS0016: private", b"other.cs(1,1): error CS0999: private",
                        b"candidate.cs(1,1): error CS0012: " + b"x"*262144):
                report.write_bytes(raw)
                with self.assertRaises(ValueError):
                    csc._diagnostics(1, root)

    def test_isolation_failure_blocks_compiler(self):
        with (patch.object(csc.iso, "_prepare", return_value=(None, None, {}, b"{}")),
              patch.object(csc, "_compile") as compile_only,
              patch.object(csc.iso, "_verify_token", side_effect=OSError("identity")),
              patch.object(csc.iso, "_module") as box, patch.object(csc.iso, "_temp_root") as job):
            with self.assertRaises(OSError):
                csc._checked_compile(box, job, None, None, None, b"pass", {})
            compile_only.assert_not_called()
            box.launch.return_value.close.assert_called_once()
