import contextlib
import io
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

import nx_profile_candidate as stage


class Candidate(TestCase):
    def setUp(self):
        self.base = Path(self.enterContext(TemporaryDirectory())).resolve()
        self.root = self.base / "NX2612"
        folder = self.root / "NXBIN"
        (folder / "python").mkdir(parents=True)
        for name in ("ugraf.exe", "run_journal.exe", "python312.dll", "python/NXOpen.pyd"):
            (folder / name).touch()
        self.build = self.enterContext(patch.object(stage.dc_mcp, "_build", return_value="1872.1500.0.0"))
        self.verify = self.enterContext(patch.object(stage.doctor, "verify", return_value={"ok": True}))
        self.enterContext(patch("subprocess.Popen", side_effect=AssertionError("no external calls")))
        self.output = self.base / "new"

    def run_candidate(self, **kwargs):
        return stage.candidate(["background"], root=self.root, **kwargs)

    def test_stage_and_reverify(self):
        result = self.run_candidate(out=self.output)
        self.assertTrue(result["candidate_written"])
        self.assertEqual(result["build"], "1872.1500.0.0")
        self.assertIn("nxak2_background", result["servers"])
        self.assertFalse(result["official_mcp_enabled"])
        self.assertEqual(self.run_candidate(check=self.output)["status"], "verified")
        self.assertEqual(self.verify.await_count, 2)

    def test_no_overwrite(self):
        self.output.mkdir()
        with self.assertRaises(FileExistsError):
            self.run_candidate(out=self.output)
        self.verify.assert_not_awaited()

    def test_disallow_nx_root_and_relative(self):
        for path in (self.root / "stage", self.root / "NXBIN/stage", Path("stage"), self.base / "a/../stage"):
            with self.assertRaises(ValueError):
                self.run_candidate(out=path)
        self.verify.assert_not_awaited()

    def test_ambiguous_is_non_executable(self):
        old = stage.adapt.discover
        with patch.object(stage.adapt, "discover", side_effect=lambda root=None:
                          old(root) if root else [self.root, self.root]):
            result = stage.candidate(["background"], out=self.output)
        self.assertEqual(result["status"], "ambiguous")
        self.assertFalse(self.output.exists())
        self.verify.assert_not_awaited()

    def test_bad_handshake_never_publishes(self):
        self.verify.return_value = {"ok": False}
        self.assertEqual(self.run_candidate(out=self.output)["status"], "handshake_failed")
        self.assertFalse(self.output.exists())

    def test_build_changed_during_handshake(self):
        def change(config):
            self.build.return_value = "1872.1700.0.0"
            return {"ok": True}
        self.verify.side_effect = change
        self.assertEqual(self.run_candidate(out=self.output)["status"], "selection_changed")
        self.assertFalse(self.output.exists())

    def test_corrupt_profile_cannot_supply_commands(self):
        self.run_candidate(out=self.output)
        file = self.output / stage.PROFILE
        modified = b'{"mcpServers":{"nxak2_adapt":{"command":"NOT_A_TRUSTED_COMMAND"}}}'
        file.write_bytes(modified)
        self.verify.reset_mock()
        audit = self.run_candidate(check=self.output)
        self.assertEqual(audit["status"], "drift")
        self.verify.assert_not_awaited()
        fresh = self.base / "repaired"
        repaired = self.run_candidate(out=fresh, repair=self.output)
        self.assertEqual(repaired["status"], "staged")
        self.assertEqual(repaired["differences"][stage.PROFILE], "changed")
        self.assertEqual(file.read_bytes(), modified)
        self.assertNotIn("NOT_A_TRUSTED_COMMAND", str(self.verify.await_args))
        self.assertEqual(self.run_candidate(check=fresh)["status"], "verified")

    def test_missing_or_moved_receipt(self):
        self.run_candidate(out=self.output)
        receipt = self.output / stage.RECEIPT
        receipt.rename(self.base / "moved")
        self.assertEqual(self.run_candidate(check=self.output)["differences"], {stage.RECEIPT: "missing"})

    def test_official_only_checked_as_prerequisite(self):
        facts = {"available": True, "server_id": "dc_test", "build": self.build.return_value}
        with patch.object(stage.dc_mcp, "describe", return_value=facts):
            result = stage.candidate(["official-mcp"], root=self.root, out=self.output)
        self.assertEqual(result["status"], "staged")
        self.assertNotIn("dc_test", result["servers"])
        self.assertNotIn("nxak2_background", result["servers"])

    def test_cli_already_exists(self):
        self.output.mkdir()
        output = io.StringIO()
        with patch("sys.argv", ["candidate", "--root", str(self.root), "--require", "background",
                                "--out", str(self.output)]), contextlib.redirect_stdout(output):
            self.assertEqual(stage.main(), 2)
        self.assertEqual(json.loads(output.getvalue())["status"], "output_exists")
