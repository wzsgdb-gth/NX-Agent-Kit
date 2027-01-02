# SPDX-License-Identifier: LicenseRef-NXAK-Personal-1.1
"""Offline guards for the opt-in NX feasibility probe. Never launch NX here."""
import ast
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import journal_probe776 as p


class ReadOnlyProbe(unittest.TestCase):
    def test_no_arbitrary_source_or_build(self):
        with patch.object(p, "_registered") as registry:
            for build in (None, [], {"source": "secret"}, "2612", "1872.1500 /other", r"D:\NX"):
                self.assertEqual(p.probe(build)["reason"], "unsupported_build")
            registry.assert_not_called()
        with self.assertRaises(TypeError):
            p.probe("1872.1500", source="secret")

    def test_runtime_requirements(self):
        with patch.object(p.iso, "_runtime_problem", return_value="blocked"), patch.object(p, "_registered") as registry:
            result = p.probe("2612.1700")
            self.assertEqual(result["reason"], "blocked")
            self.assertFalse(result["execution_authorized"])
            registry.assert_not_called()

    def test_installation_failure_stops_before_launch(self):
        with (patch.object(p.iso, "_runtime_problem", return_value=None),
              patch.object(p, "_registered", side_effect=ValueError("private")),
              patch.object(p.iso, "_module") as load):
            result = p.probe("1872.1500")
            self.assertEqual(result["stage"], "installation")
            self.assertNotIn("private", str(result))
            self.assertFalse(result["runner_resumed"])
            load.assert_not_called()

    def test_no_inherited_credentials(self):
        root, work = Path("nx"), Path("work")
        with patch.dict(p.os.environ, {"SPLM_LICENSE_SERVER": "private", "PYTHONPATH": "private",
                                      "NXAK776_RECEIPT": "private"}):
            env = p._environment(root, work, "system")
            self.assertNotIn("private", str(env))
            self.assertEqual(env["PATH"], str(root / "NXBIN"))
            self.assertEqual(env["HOME"], str(work / "output"))
            self.assertEqual(env["UGII_TMP_DIR"], env["HOME"])
            self.assertEqual(env["NXAK776_RECEIPT"], str(work / "output" / p._RECEIPT))

    def test_receipt_required_even_if_exit_zero(self):
        marker = b"NXAK776-EMPTY-SESSION"
        self.assertEqual(p._classify(marker + b"\r\n", 0, "empty_session"), "read_only_session_observed")
        for output, code in ((marker, 1), (b"", 0), (b"echo " + marker, 0), (marker + b"X", 0),
                             (marker + b"\n" + marker, 0), (marker + b"\nNXAK776-TRACE-UNAVAILABLE", 0)):
            self.assertEqual(p._classify(output, code, "empty_session"), "no_session_receipt")
        for stage in (*p._STAGES[:-1], "unobserved", "nonempty_session", "invalid_trace"):
            self.assertEqual(p._classify(marker, 0, stage), "no_session_receipt")
        self.assertEqual(p._classify(b"", 0xc0000022, "unobserved"), "access_denied")

    def test_fixed_journal_protocol_and_trace(self):
        tree = ast.parse(p._JOURNAL, feature_version=(3, 6))
        writes = sorted((node.lineno, node.args[0].value) for node in ast.walk(tree)
                        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
                        and node.func.attr == "write")
        self.assertEqual([raw for _, raw in writes], [
            b"journal_entered\n", b"nxopen_imported\n", b"session_acquired\n",
            b"empty_session\n", b"nonempty_session\n"])
        with TemporaryDirectory() as tmp, patch.object(p.iso, "_local", side_effect=lambda path: path):
            root = Path(tmp)
            trace = root / "output" / p._RECEIPT
            trace.parent.mkdir()
            self.assertEqual(p._progress(root), "unobserved")
            prefix = b""
            for stage, (_, line) in zip(p._STAGES, writes):
                prefix += line
                trace.write_bytes(prefix)
                self.assertEqual(p._progress(root), stage)
            trace.write_bytes(prefix[:-len(writes[3][1])] + writes[4][1])
            self.assertEqual(p._progress(root), "nonempty_session")
            for data in (b"", b"empty_session\n", prefix[:-1], prefix + b"private", prefix * 2):
                trace.write_bytes(data)
                self.assertEqual(p._progress(root), "invalid_trace")
            trace.write_bytes(b"x" * 129)
            with self.assertRaises(ValueError):
                p._progress(root)

    def test_timeout_even_if_last_stage_was_written(self):
        def timeout(box, job, root, base, stack, state):
            state.update(journal_stage="empty_session", runner_resumed=True)
            raise subprocess.TimeoutExpired("private", 2)
        with (TemporaryDirectory() as temp,
              patch.object(p.iso, "_runtime_problem", return_value=None),
              patch.object(p.iso, "_local", side_effect=lambda path: path),
              patch.object(p.iso, "_temp_root", return_value=Path(temp)),
              patch.object(p, "_registered"), patch.object(p.iso, "_module"),
              patch.object(p, "_exercise", side_effect=timeout)):
            result = p.probe("1872.1500")
            self.assertEqual(result["journal_stage"], "empty_session")
            self.assertEqual(result["status"], "rejected")
            self.assertEqual(result["reason"], "timeout")
            self.assertFalse(result["execution_authorized"])

    def test_keywords_not_raw_logs(self):
        self.assertEqual(p._signals(b"private license checkout failed"), {"license", "license_unavailable"})
        self.assertIn("access_denied", p._signals("拒绝访问".encode("gbk")))

    def test_timeout_fails_closed(self):
        with (TemporaryDirectory() as temp,
              patch.object(p.iso, "_runtime_problem", return_value=None),
              patch.object(p.iso, "_local", side_effect=lambda path: path),
              patch.object(p.iso, "_temp_root", return_value=Path(temp)),
              patch.object(p, "_registered"), patch.object(p.iso, "_module"),
              patch.object(p, "_exercise", side_effect=subprocess.TimeoutExpired("private", 2)) as attempt):
            result = p.probe("2612.1700")
            attempt.assert_called_once()
            self.assertEqual(result["reason"], "timeout")
            self.assertTrue(result["staging_removed"])
            self.assertNotIn("private", str(result))
            self.assertFalse(result["execution_authorized"])
            self.assertFalse(result["retry_allowed"])
            self.assertFalse(list(Path(temp).iterdir()))
