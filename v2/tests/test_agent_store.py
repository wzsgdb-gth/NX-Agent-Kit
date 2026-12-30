import os
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

import agent_store as store


class AgentStore(TestCase):
    def setUp(self):
        self.home = Path(self.enterContext(TemporaryDirectory())).resolve()
        self.enterContext(patch.dict(os.environ, LOCALAPPDATA=str(self.home)))
        self.rows = [dict(root=str(self.home / name)) for name in ("NX1", "NX2")]
        for row in self.rows:
            Path(row["root"]).mkdir()

    def test_default_scan_create_and_reuse(self):
        path = self.home / "NXAK-Local"
        with self.assertRaises(ValueError):
            store.resolve(None, self.rows, create=False)
        self.assertFalse(path.exists())
        self.assertEqual(store.resolve(None, self.rows, create=True), path)
        (path / "keep").touch()
        for flag in (True, False):
            self.assertEqual(store.resolve(path, self.rows, create=flag), path)
        self.assertTrue((path / "keep").exists())

    def test_explicit_and_missing_environment(self):
        del os.environ["LOCALAPPDATA"]
        with self.assertRaises(ValueError):
            store.resolve(None, self.rows, create=True)
        path = self.home / "chosen"
        self.assertEqual(store.resolve(path, self.rows, create=True), path)
        self.assertTrue(path.is_dir())

    def test_unsafe_path_no_writes(self):
        package = self.home / "package"
        package.mkdir()
        self.enterContext(patch.object(store, "PACKAGE", package))
        file = self.home / "file"
        file.touch()
        paths = [Path("relative"), Path(self.home.anchor), self.home / "missing/child",
                 self.home / "NX1", self.home / "NX2/cache", file, package / "child",
                 self.home / "NX1/../cache", self.home / "pv-aaaaaaaaaaaaaaaa-1",
                 self.home / "RO-1234567890123456-8", Path("//server/share/cache")]
        before = set(self.home.rglob("*"))
        for path in paths:
            for create in (False, True):
                with self.subTest(path=path, create=create), self.assertRaises(ValueError):
                    store.resolve(path, self.rows, create=create)
        self.assertEqual(set(self.home.rglob("*")), before)

    def test_marker_and_nested_slot(self):
        path = self.home / "renamed"
        path.mkdir()
        (path / store.MARKER).touch()
        for rejected in (path, path / "child"):
            with self.assertRaises(ValueError):
                store.resolve(rejected, self.rows, create=True)
        self.assertFalse((path / "child").exists())

    def test_redirected_parent_rejected_before_creation(self):
        path = self.home / "cache"
        with patch.object(store.candidates, "_local", side_effect=ValueError("redirect")):
            with self.assertRaises(ValueError):
                store.resolve(path, self.rows, create=True)
        self.assertFalse(path.exists())
