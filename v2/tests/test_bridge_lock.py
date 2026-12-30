from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

import bridge_lock as lock


class BridgeLock(TestCase):
    def setUp(self):
        self.home = Path(self.enterContext(TemporaryDirectory())).resolve()
        self.store = self.home / "cache"
        self.store.mkdir()
        self.file = self.store / lock.LOCK

    def test_nonblocking_competition_and_independent_stores(self):
        other = self.home / "other"
        other.mkdir()
        with lock.exclusive(self.store):
            original = self.file.stat()
            for _ in range(2):
                with self.assertRaises(ValueError), lock.exclusive(self.store):
                    self.fail("reentrant lock")
            with lock.exclusive(other):
                self.assertTrue(self.file.is_file())
        with lock.exclusive(self.store):
            self.assertEqual(self.file.stat().st_ino, original.st_ino)
        self.assertEqual(self.file.read_bytes(), b"")

    def test_exception_propagates_and_lock_releases(self):
        with self.assertRaisesRegex(OSError, "operation failed"), lock.exclusive(self.store):
            raise OSError("operation failed")
        with lock.exclusive(self.store):
            self.assertTrue(self.file.exists())

    def test_invalid_store_never_created(self):
        for path in (self.home / "missing", Path("cache"), self.store / ".." / "cache"):
            with self.assertRaises(ValueError), lock.exclusive(path):
                self.fail("unexpected lock")
        self.assertFalse((self.home / "missing").exists())
        self.assertFalse(self.file.exists())

    def test_existing_content_preserved(self):
        self.file.write_bytes(b"unrelated")
        with self.assertRaises(ValueError), lock.exclusive(self.store):
            self.fail("unexpected lock")
        self.assertEqual(self.file.read_bytes(), b"unrelated")

    def test_empty_hardlink_rejected(self):
        target = self.home / "target"
        target.touch()
        self.file.hardlink_to(target)
        with self.assertRaises(ValueError), lock.exclusive(self.store):
            self.fail("unexpected lock")
        self.assertTrue(self.file.samefile(target))

    def test_failed_recheck_releases_descriptor(self):
        with patch.object(lock.candidates, "_local", side_effect=[(1, 2), (1, 3)]):
            with self.assertRaises(ValueError), lock.exclusive(self.store):
                self.fail("changed store")
        with lock.exclusive(self.store):
            self.assertTrue(self.file.exists())
