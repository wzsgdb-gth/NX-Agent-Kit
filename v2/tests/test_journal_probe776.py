# SPDX-License-Identifier: LicenseRef-NXAK-Personal-1.1
"""Offline guards for the opt-in NX feasibility probe. Never launch NX here."""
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
        with patch.dict(p.os.environ, {"SPLM_LICENSE_SERVER": "private", "PYTHONPATH": "private"}):
            env = p._environment(root, work, "system")
            self.assertNotIn("private", str(env))
            self.assertEqual(env["PATH"], str(root / "NXBIN"))
            self.assertEqual(env["HOME"], str(work / "output"))
            self.assertEqual(env["UGII_TMP_DIR"], env["HOME"])

    def test_receipt_required_even_if_exit_zero(self):
        marker = b"NXAK776-EMPTY-SESSION"
        self.assertEqual(p._classify(marker + b"\r\n", 0), "read_only_session_observed")
        for output, code in ((marker, 1), (b"", 0), (b"echo " + marker, 0), (marker + b"X", 0)):
            self.assertEqual(p._classify(output, code), "no_session_receipt")
        self.assertEqual(p._classify(b"", 0xc0000022), "access_denied")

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
