# SPDX-License-Identifier: LicenseRef-NXAK-Personal-1.1
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import build_candidate as candidate
import workbuddy_plugin770 as plugin


class Candidate776(unittest.TestCase):
    def test_committed_pins(self):
        self.assertEqual(candidate.ENGINE, plugin.ENGINE)
        for pin in (plugin.ENGINE, plugin.CANDIDATE_ENGINE):
            self.assertRegex(pin, r"\A[0-9a-f]{64}\Z")
        self.assertNotEqual(plugin.ENGINE, plugin.CANDIDATE_ENGINE)
        self.assertEqual(candidate._target(True), (
            plugin.CANDIDATE_ENGINE, "NX-Agent-Kit-v2-0.7.76-candidate.zip"))

    def test_keep_stable_distinct(self):
        self.assertEqual(candidate._target(False), (plugin.ENGINE, candidate.NAME))
        with patch.object(plugin, "CANDIDATE_ENGINE", "a"*64):
            pin, name = candidate._target(True)
            self.assertEqual(pin, "a"*64)
            self.assertNotEqual(name, candidate.NAME)
            self.assertIn("0.7.76-candidate", name)

    def test_unreviewed_or_wrong_bytes_never_produce_output(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "release"
            for value in (None, "", "g"*64, candidate.ENGINE, "a"*64):
                with patch.object(plugin, "CANDIDATE_ENGINE", value), patch.object(
                        candidate.pack, "build", side_effect=lambda p: p.write_bytes(b"unreviewed")):
                    with self.assertRaises(ValueError):
                        candidate.build(out, candidate776=True)
                    self.assertFalse(out.exists())
