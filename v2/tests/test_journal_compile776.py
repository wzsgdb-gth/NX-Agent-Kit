# SPDX-License-Identifier: LicenseRef-NXAK-Personal-1.1
"""Offline guard and framing checks. Actual AppContainer runs use the isolated CLI."""
import ast
import contextlib
import hashlib
import io
import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch

import journal_compile776 as compiler


class Buffer(io.BytesIO):
    def close(self):
        self.snapshot = self.getvalue()
        super().close()


class CompileDiagnostics(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch("subprocess.Popen", side_effect=AssertionError("offline only")))

    def test_size_counts_bytes_and_blocks_before_start(self):
        self.assertEqual(len(compiler._source("a" * 65536)), 65536)
        self.assertEqual(len(compiler._source("é" * 32768)), 65536)
        for value in (None, {}, True, b"", b" ", b"\xef\xbb\xbf", b"\x00", b"\xff",
                      b"a" * 65537, "\udcff", "é" * 32769):
            with patch.object(compiler.iso, "_runtime_problem") as probe:
                result = compiler.diagnose(value)
                self.assertEqual(result["status"], "rejected")
                self.assertFalse(result["execution_authorized"])
                probe.assert_not_called()
        with self.assertRaises(TypeError):
            compiler.diagnose("pass", authorized=True)

    def test_no_path_message_or_source_leak_on_denial(self):
        with patch.object(compiler.iso, "_runtime_problem", return_value=None), \
             patch.object(compiler.iso, "_module", side_effect=ValueError("private")):
            result = compiler.diagnose("private")
            self.assertNotIn("private", json.dumps(result))
            self.assertEqual(result["reason"], "adapters")
            self.assertEqual(result["source_sha256"], hashlib.sha256(b"private").hexdigest())

    def test_fixed_bootstrap_only_compiles_in_memory(self):
        calls = [node.func.id for node in ast.walk(ast.parse(compiler._BOOT))
                 if isinstance(node, ast.Call) and isinstance(node.func, ast.Name)]
        self.assertEqual(calls.count("compile"), 1)
        self.assertFalse({"exec", "eval", "__import__"}.intersection(calls))
        self.assertTrue(compiler._BOOT.startswith(compiler.iso._CHILD))
        self.assertLess(compiler._BOOT.index("sys.addaudithook"), compiler._BOOT.index("compile("))

    def test_sanitized_reply(self):
        self.assertEqual(compiler._parse(b'["expected_colon",1,5]'),
                         dict(status="syntax_error", reason="expected_colon", line=1, column=5))
        for reply in (b"null", b"invalid", b'["syntax_valid",true,0]', b'["syntax_valid",0,1]',
                      b'["syntax_valid",0,0,"extra"]', b'["secret",0,0]',
                      b'["indentation",-1,0]', b'["indentation",1,70000]', b" " * 129):
            with self.assertRaises(ValueError):
                compiler._parse(reply)

    def _fixture(self):
        box, job = Mock(), Mock()
        worker = box.launch.return_value
        worker.stdin = Buffer()
        worker.stdout = io.BytesIO(b'{}\n["syntax_valid",0,0]\n')
        worker.wait.return_value = 0
        worker.poll.return_value = None
        job.limits.return_value = contextlib.nullcontext()
        for method, result in (("_prepare", ("stage", "sentinel", {}, b"{}")),
                               ("_verify_token", None), ("_verify_stage", None)):
            self.enterContext(patch.object(compiler.iso, method, return_value=result))
        return box, job, worker

    def test_no_source_before_controls(self):
        for method, expected in (("_verify_token", b""), ("_verify_stage", b"G{}\n")):
            box, job, worker = self._fixture()
            with patch.object(compiler.iso, method, side_effect=OSError("unverified")):
                with self.assertRaises(OSError):
                    compiler._compile(box, job, None, None, b"private")
            self.assertEqual(worker.stdin.getvalue(), expected)
            box.launch.assert_called_once_with("stage", {}, compiler._BOOT, [])
            worker.close.assert_called_once()

    def test_fixed_packet_and_cleanup(self):
        box, job, worker = self._fixture()
        result = compiler._compile(box, job, None, None, b"raise AssertionError")
        self.assertEqual(result, {"status": "syntax_valid"})
        self.assertEqual(worker.stdin.snapshot, b"G{}\nC\x14\x00\x00\x00raise AssertionError")
        worker.wait.assert_called_once_with(timeout=12)
        worker.close.assert_called_once()

    def test_timeout_and_cleanup_failure_never_approve(self):
        for failure in ("wait", "close"):
            box, job, worker = self._fixture()
            getattr(worker, failure).side_effect = subprocess.TimeoutExpired("private", 1)
            with self.assertRaises(subprocess.TimeoutExpired):
                compiler._compile(box, job, None, None, b"pass")
            worker.close.assert_called_once()
            box.launch.assert_called_once()

    def test_positive_diagnostics_are_never_execution_grants(self):
        with TemporaryDirectory() as base, \
             patch.object(compiler.iso, "_runtime_problem", return_value=None), \
             patch.object(compiler.iso, "_module"), \
             patch.object(compiler.iso, "_temp_root", return_value=Path(base)), \
             patch.object(compiler.iso, "_local", side_effect=lambda path: path), \
             patch.object(compiler, "_compile", return_value={"status": "syntax_valid"}):
            result = compiler.diagnose("pass")
            self.assertEqual(result["status"], "syntax_valid")
            self.assertTrue(result["cleanup_verified"])
            self.assertFalse(result["execution_authorized"])
            self.assertFalse(result["nx_started"])
            self.assertFalse(result["source_executed"])
            self.assertFalse(result["retry_allowed"])
            self.assertFalse(list(Path(base).iterdir()))
