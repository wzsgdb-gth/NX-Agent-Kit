import os
from pathlib import Path
import stat
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch

from resident import candidates


class Candidates(TestCase):
    def setUp(self):
        temp = self.enterContext(TemporaryDirectory())
        self.store = Path(temp).resolve() / "本机候选"
        self.store.mkdir()

    def add(self, name, marker=b"{}"):
        folder = self.store / name
        folder.mkdir(parents=True)
        (folder / "candidate.json").write_bytes(marker)
        return folder

    def test_only_direct_children_sorted(self):
        self.assertEqual(candidates.discover(self.store), [])
        z = self.add("z")
        a = self.add("a", b'{"name":"test"}')
        self.add("nested/deeper", b"invalid")
        (self.store / "candidate.json").write_bytes(b"invalid")
        (z / "candidate.py").write_text("raise AssertionError")
        (z / "test.dll").write_bytes(b"not executable")
        self.assertEqual(candidates.discover(self.store), [a, z])

    def test_invalid_store(self):
        for path in (None, str(self.store), Path("."), self.store / "missing",
                     self.store / ".." / self.store.name, Path("//server/share/store")):
            with self.subTest(path=path), self.assertRaises(ValueError):
                candidates.discover(path)

    def test_marker_format_and_size(self):
        file = self.add("a") / "candidate.json"
        file.write_bytes(b"{}" + b" " * 32766)
        self.assertEqual(candidates.discover(self.store), [file.parent])
        for data in (b"", b"{}" + b" " * 32767, b"\xff", b"{", b"[]", b"null",
                     b'{"a":{"b":1,"b":2}}', b'{"a":NaN}', b'{"a":1e999}'):
            file.write_bytes(data)
            with self.subTest(length=len(data)), self.assertRaises(ValueError):
                candidates.discover(self.store)
        file.unlink()
        file.mkdir()
        with self.assertRaises(ValueError):
            candidates.discover(self.store)

    def test_hardlinked_marker(self):
        marker = self.add("a") / "candidate.json"
        os.link(marker, self.store / "other")
        with self.assertRaises(ValueError):
            candidates.discover(self.store)

    def test_redirected_ancestor_child_or_marker(self):
        folder = self.add("a")
        original = Path.lstat
        for target in (self.store.parent, self.store, folder, folder / "candidate.json"):
            def redirected(path, target=target):
                if path == target:
                    return SimpleNamespace(st_mode=stat.S_IFDIR,
                                           st_file_attributes=stat.FILE_ATTRIBUTE_REPARSE_POINT)
                return original(path)

            with patch.object(Path, "lstat", redirected), self.assertRaises(ValueError):
                candidates.discover(self.store)

    def test_marker_changed_while_reading(self):
        self.add("a")
        with patch.object(candidates.os, "fstat", return_value=self.store.stat()):
            with self.assertRaises(ValueError):
                candidates.discover(self.store)

    def test_direct_entry_limit(self):
        for i in range(256):
            (self.store / str(i)).touch()
        self.assertEqual(candidates.discover(self.store), [])
        (self.store / "extra").touch()
        with self.assertRaises(ValueError):
            candidates.discover(self.store)

    def test_candidate_limit(self):
        expected = [self.add(str(i)) for i in range(32)]
        self.assertEqual(candidates.discover(self.store), sorted(expected))
        self.add("extra")
        with self.assertRaises(ValueError):
            candidates.discover(self.store)
