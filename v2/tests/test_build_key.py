"""Offline build identity checks. Only temporary stand-ins for NX and .NET."""

import os
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from resident import build_key


class BuildKey(TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory())).resolve()
        self.files = [
            self.root / name for name in (
                "NX/NXBIN/ugraf.exe", "Windows/Microsoft.NET/Framework64/v4.0.30319/csc.exe",
                "NX/NXBIN/managed/NXOpen.dll", "NX/NXBIN/managed/NXOpen.Utilities.dll",
                "package/v2/resident/Bridge.cs", "package/v2/resident/NxPlugin.cs",
            )
        ]
        self.probe = self.root / "package/tools/preview2/bridge_probe.py"
        for path in [*self.files, self.probe]:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(path.name.encode())
        self.enterContext(patch.object(build_key, "_PROBE", self.probe))

    def test_package_relocation_and_metadata(self):
        first = build_key.identity(self.files)
        self.assertRegex(first, "^[0-9a-f]{64}$")
        self.assertEqual(first, build_key.identity(tuple(self.files)))
        copy = self.root / "new-release"
        shutil.copytree(self.root / "package", copy)
        moved = self.files[:4] + [copy / "v2/resident" / p.name for p in self.files[4:]]
        with patch.object(build_key, "_PROBE", copy / "tools/preview2/bridge_probe.py"):
            self.assertEqual(first, build_key.identity(moved))
        self.files[0].touch()
        self.assertEqual(first, build_key.identity(self.files))

    def test_installation_and_compiler_relocation(self):
        first = build_key.identity(self.files)
        for name in ("NX", "Windows"):
            copy = self.root / "other" / name
            shutil.copytree(self.root / name, copy)
            files = [copy / p.relative_to(self.root / name) if p.is_relative_to(self.root / name)
                     else p for p in self.files]
            self.assertNotEqual(first, build_key.identity(files))

    def test_every_input_and_recipe_bound(self):
        first = build_key.identity(self.files)
        for path in [*self.files, self.probe]:
            original = path.read_bytes()
            path.write_bytes(b"X" + original[1:])
            self.assertNotEqual(first, build_key.identity(self.files))
            path.write_bytes(original)

    def test_bad_input_lists(self):
        files = self.files
        for invalid in (None, files[:-1], files + files[:1], files[::-1],
                        [files[1], *files[1:]], [str(files[0]), *files[1:]],
                        [Path("ugraf.exe"), *files[1:]]):
            with self.assertRaises(ValueError):
                build_key.identity(invalid)

    def test_empty_or_directory(self):
        self.files[0].write_bytes(b"")
        with self.assertRaises(ValueError):
            build_key.identity(self.files)
        self.files[0].unlink()
        self.files[0].mkdir()
        with self.assertRaises(ValueError):
            build_key.identity(self.files)

    def test_hard_link_and_redirected_parent(self):
        os.link(self.files[0], self.root / "alias")
        with self.assertRaises(ValueError):
            build_key.identity(self.files)
        (self.root / "alias").unlink()
        original = Path.lstat
        parent = self.probe.parent

        def redirected(path):
            if path == parent:
                from types import SimpleNamespace
                return SimpleNamespace(st_mode=original(path).st_mode, st_file_attributes=0x400)
            return original(path)

        with patch.object(Path, "lstat", redirected), self.assertRaises(ValueError):
            build_key.identity(self.files)

    def test_earlier_file_changes_while_reading_last(self):
        original = build_key._digest

        def change(path, stamp):
            result = original(path, stamp)
            if path == self.probe:
                self.files[0].write_bytes(b"altered")
            return result

        with patch.object(build_key, "_digest", change), self.assertRaises(ValueError):
            build_key.identity(self.files)
