from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

import preview_ready as app


class Ready(TestCase):
    def setUp(self):
        self.store = Path(self.enterContext(TemporaryDirectory())).resolve()
        self.root = self.store / "NX"
        self.root.mkdir()
        self.exe = self.root / "NXBIN/ugraf.exe"
        self.exe.parent.mkdir()
        self.exe.touch()
        self.row = dict(root=str(self.root), version="1872", fingerprint="a"*64)
        self.key = "b"*64
        self.enterContext(patch.object(app.local, "choose", return_value=self.row))
        self.identity = self.enterContext(patch.object(app.preview_build, "identity", return_value=self.key))
        self.build = self.enterContext(patch.object(app.preview_build, "build", side_effect=self.compile))
        self.proc = self.enterContext(patch.object(app.target, "select", return_value=dict(pid=1, started="5")))
        self.live = self.enterContext(patch.object(app.session, "discover",
                                                  return_value=dict(partial=False, candidates=[])))

    def compile(self, row, folder):
        dll = folder / app.DLL
        dll.write_bytes(b"first")
        return dll

    def prepare(self):
        return app.run("prepare", self.root, self.store, self.key)

    def review(self, sha):
        return app.run("review", self.root, self.store, self.key, expected=sha)

    def test_reuse_and_review(self):
        info = self.prepare()
        self.assertTrue(info["created"])
        self.assertFalse(self.prepare()["created"])
        self.build.assert_called_once()
        self.proc.assert_not_called()
        result = self.review(info["dll_sha256"])
        self.assertEqual(result["next_action"], "load_in_idle_test_session_and_confirm")
        self.assertFalse(result["write_authorized"] or result["automatic_load"])

    def test_review_checks_exact_executable(self):
        digest = self.prepare()["dll_sha256"]
        self.review(digest)
        self.assertEqual(self.proc.call_args.args[0]["executable"], str(self.exe))
        legacy = self.root / "UGII/ugraf.exe"
        legacy.parent.mkdir()
        legacy.touch()
        app.run("review", self.root, self.store, self.key, expected=digest, executable=str(legacy))
        self.assertEqual(self.proc.call_args.args[0]["executable"], str(legacy))
        self.assertNotIn("executable", self.row)

    def test_no_implicit_repair(self):
        with self.assertRaises(ValueError):
            self.review("0"*64)
        self.build.assert_not_called()
        info = self.prepare()
        Path(info["dll"]).write_bytes(b"changed")
        with self.assertRaises(ValueError):
            self.prepare()
        self.build.assert_called_once()

    def test_different_key_or_digest(self):
        info = self.prepare()
        with self.assertRaises(ValueError):
            self.review("0"*64)
        self.proc.assert_not_called()
        self.identity.return_value = "f"*64
        with self.assertRaises(ValueError):
            self.review(info["dll_sha256"])

    def test_changed_during_build(self):
        self.identity.side_effect = [self.key, "a"*64]
        with self.assertRaises(ValueError):
            self.prepare()
        self.assertFalse((self.store / self.key / "preview.json").exists())

    def test_existing_and_incomplete_sessions(self):
        sha = self.prepare()["dll_sha256"]
        for partial, rows in [(True, []), (False, [{"pid_hint": 1}]), (False, [{"pid_hint": None}])]:
            self.live.return_value = dict(partial=partial, candidates=rows)
            self.assertEqual(self.review(sha)["next_action"], "check_existing_bridge")
        self.proc.return_value = None
        self.assertEqual(self.review(sha)["next_action"], "start_matching_nx_then_review")

    def test_pid_reuse(self):
        sha = self.prepare()["dll_sha256"]
        self.proc.side_effect = [dict(pid=1, started="1"), dict(pid=1, started="2")]
        with self.assertRaises(ValueError):
            self.review(sha)
