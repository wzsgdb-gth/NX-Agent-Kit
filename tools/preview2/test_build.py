"""Offline Preview 03.3. Build and independent reopen are both simulated."""
import hashlib
import json
import math
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import build


if __package__:
    from . import cylinder_fixture as fixture
else:
    import cylinder_fixture as fixture


class Build(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name).resolve()
        self.root = self.base / "NX 1872"
        self.runner = self.root / "NXBIN/run_journal.exe"
        self.runner.parent.mkdir(parents=True)
        self.runner.write_bytes(b"fixture only")
        self.output = self.base / "法兰 01"
        self.source = self.output / "model.prt"
        self.raw = (HERE / "flange.json").read_bytes()
        self.sample = json.loads(self.raw)
        self.volume = 13110 * math.pi
        self.geometry = dict(units="mm", solid_count=1, bounds=[-40,-40,0,40,40,10],
                             volume_mm3=self.volume, face_count=8, cylinders=fixture.cylinders())
        self.enterContext(patch("subprocess.run", side_effect=AssertionError("must stay offline")))
        self.enterContext(patch("subprocess.Popen", side_effect=AssertionError("must stay offline")))
        self.real_launch = build.launch
        self.launch = self.enterContext(patch.object(build, "launch", side_effect=self.generate))
        self.reopen = self.enterContext(patch.object(build, "reopen", return_value=self.geometry.copy()))

    def generate(self, root, output, digest):
        self.assertEqual(root, self.root)
        self.assertTrue(output.is_dir())
        self.assertFalse((output / "model.prt").exists())
        (output / "model.prt").write_bytes(b"simulated NX output")
        return self.volume

    def check(self, result, status):
        self.assertEqual(result["status"], status, result)
        self.assertIs(result["retry_allowed"], False)
        self.assertIn("request_id", result)
        self.assertIn("measured", result)
        json.dumps(result, allow_nan=False)
        if status == "verified":
            self.assertIsNone(result["error"])
            self.assertEqual(result["measured"], self.geometry)
        else:
            self.assertIsInstance(result["error"], str)
            self.assertTrue(result["error"].strip())
        if status == "rejected":
            self.assertIsNone(result["measured"])

    def execute(self):
        return build.build(self.raw, self.root, self.output, allow_write=True)

    def test_ugii_launch_and_reopen(self):
        (self.root / "NXBIN").rename(self.root / "UGII")
        def fake(args, *, cwd, env, **kwargs):
            self.assertEqual(args[0], str(self.root / "UGII/run_journal.exe"))
            volume = self.generate(self.root, cwd, env["NXAK_BUILD_DIGEST"])
            (cwd / "saved.json").write_text(json.dumps(dict(
                digest=env["NXAK_BUILD_DIGEST"], volume_mm3=volume)))

        self.launch.side_effect = self.real_launch
        with patch.object(subprocess, "run", side_effect=fake) as run:
            self.check(self.execute(), "verified")
            run.assert_called_once()
        self.reopen.assert_called_once()

    def test_parent_pin_blocks_reselection_then_unwinds(self):
        with build.pinned_runner(self.root):
            self.runner.write_bytes(b"changed")
            self.check(self.execute(), "rejected")
            self.launch.assert_not_called()
        self.check(self.execute(), "verified")

    def test_runner_changed_before_launch(self):
        original = build.exclusive

        def stage(path, data):
            original(path, data)
            if path.name == "request.json":
                self.runner.write_bytes(b"replacement")

        with patch.object(build, "exclusive", side_effect=stage):
            self.check(self.execute(), "uncertain")
        self.launch.assert_not_called()
        self.reopen.assert_not_called()

    def test_switch_between_launch_and_reopen(self):
        (self.root / "NXBIN").rename(self.root / "UGII")

        def switch(*args):
            volume = self.generate(*args)
            self.runner.parent.mkdir()
            self.runner.write_bytes(b"fixture only")
            return volume

        self.launch.side_effect = switch
        self.check(self.execute(), "uncertain")
        self.launch.assert_called_once()
        self.reopen.assert_not_called()

    def test_runner_changed_during_reopen(self):
        def change(root, source):
            self.runner.write_bytes(b"replacement")
            return self.geometry.copy()

        self.reopen.side_effect = change
        self.check(self.execute(), "uncertain")
        self.launch.assert_called_once()
        self.reopen.assert_called_once()

    def test_verified_once(self):
        result = self.execute()
        self.check(result, "verified")
        self.assertEqual(result["request_id"], self.sample["request_id"])
        self.launch.assert_called_once()
        self.reopen.assert_called_once_with(self.root, self.source)
        self.assertEqual(self.source.read_bytes(), b"simulated NX output")
        self.assertEqual(result["model_sha256"], hashlib.sha256(self.source.read_bytes()).hexdigest())
        self.assertEqual(result["request_sha256"], hashlib.sha256(self.raw).hexdigest())
        self.assertEqual(json.loads((self.output / "receipt.json").read_bytes()), result)

    def test_default_is_not_authorized(self):
        self.check(build.build(self.raw, self.root, self.output), "rejected")
        for grant in (1, "yes", None):
            self.check(build.build(self.raw, self.root, self.output, allow_write=grant), "rejected")
        self.assertFalse(self.output.exists())
        self.launch.assert_not_called()
        self.reopen.assert_not_called()

    def test_invalid_request_never_starts_runner(self):
        for raw in (b"not json", b"{}", json.dumps(dict(self.sample, preview=False)).encode(),
                    json.dumps(dict(self.sample, engine="foreground")).encode(),
                    json.dumps(dict(self.sample, params={})).encode()):
            with self.subTest(raw=raw[:40]):
                self.check(build.build(raw, self.root, self.output, allow_write=True), "rejected")
                self.assertFalse(self.output.exists())
        self.launch.assert_not_called()
        self.reopen.assert_not_called()

    def test_missing_runner(self):
        self.runner.unlink()
        self.check(self.execute(), "rejected")
        self.launch.assert_not_called()
        self.reopen.assert_not_called()

    def test_require_fresh_absolute_output(self):
        self.output.mkdir()
        for output in (self.output, self.base / "missing" / "part", Path("relative")):
            with self.subTest(output=output):
                self.check(build.build(self.raw, self.root, output, allow_write=True), "rejected")
        self.assertFalse(list(self.output.iterdir()))
        self.assertFalse((self.base / "missing").exists())
        self.launch.assert_not_called()
        self.reopen.assert_not_called()

    def test_no_overwrite_after_success(self):
        self.check(self.execute(), "verified")
        before = self.source.read_bytes()
        self.check(self.execute(), "rejected")
        self.assertEqual(self.source.read_bytes(), before)
        self.launch.assert_called_once()
        self.reopen.assert_called_once()

    def test_timeout_preserves_output_and_prevents_replay(self):
        def timeout(*args, **kwargs):
            self.generate(*args, **kwargs)
            raise subprocess.TimeoutExpired("runner", 600)
        self.launch.side_effect = timeout
        self.check(self.execute(), "uncertain")
        self.assertTrue(self.source.is_file())
        self.check(self.execute(), "rejected")
        self.launch.assert_called_once()
        self.reopen.assert_not_called()

    def test_missing_artifact(self):
        self.launch.side_effect = None
        self.launch.return_value = self.volume
        self.check(self.execute(), "uncertain")
        self.launch.assert_called_once()
        self.reopen.assert_not_called()

    def test_reopen_error_is_not_an_instruction_to_rebuild(self):
        self.reopen.side_effect = OSError("reopen failed")
        self.check(self.execute(), "uncertain")
        self.check(self.execute(), "rejected")
        self.launch.assert_called_once()
        self.reopen.assert_called_once()
        self.assertTrue(self.source.is_file())

    def test_reopen_must_confirm_geometry(self):
        for i, change in enumerate((dict(units="in"), dict(solid_count=2),
                                    dict(bounds=[-40,-40,0,40,40,20]),
                                    dict(volume_mm3=self.volume / 2), dict(face_count=6))):
            with self.subTest(change=change):
                self.reopen.return_value = dict(self.geometry, **change)
                out = self.base / ("case" + str(i))
                result = build.build(self.raw, self.root, out, allow_write=True)
                self.check(result, "uncertain")
                self.assertEqual(self.launch.call_count, i + 1)
                self.assertEqual(self.reopen.call_count, i + 1)

    def test_disagreeing_initial_volume(self):
        def wrong_volume(*args, **kwargs):
            return self.generate(*args, **kwargs) / 2
        self.launch.side_effect = wrong_volume
        self.check(self.execute(), "uncertain")
        self.launch.assert_called_once()

    def test_request_changed_during_reopen(self):
        def edit(root, source):
            (source.parent / "request.json").write_bytes(b"{}")
            return self.geometry.copy()
        self.reopen.side_effect = edit
        self.check(self.execute(), "uncertain")
        self.launch.assert_called_once()
        self.reopen.assert_called_once()

    def test_output_changed_during_reopen(self):
        def change(root, source):
            source.write_bytes(b"changed")
            return self.geometry.copy()
        self.reopen.side_effect = change
        self.check(self.execute(), "uncertain")
        self.launch.assert_called_once()
        self.reopen.assert_called_once()


if __name__ == "__main__":
    unittest.main()
