import io
import zipfile
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

import package_v2 as pack


class TrialPackage(TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory())).resolve()
        for name in pack.FILES:
            path = self.root / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(b"content\n")
        self.out = self.root / "dist" / "kit.zip"

    def test_reproducible_and_independent(self):
        for name in (
            "v2/client.json",
            "v2/model.prt",
            "v2/local.py",
            "v2/secret.key",
            "v2/custom.md",
            "agent.py",
            "setup.ps1",
        ):
            (self.root / name).write_bytes(b"not for sharing")
        info = pack.build(self.out, self.root)
        self.assertEqual(info, pack.verify(self.out))
        with zipfile.ZipFile(self.out) as z:
            self.assertEqual(z.namelist(), [*pack.FILES, pack.MANIFEST])
            self.assertTrue(
                {
                    "LICENSE",
                    "LICENSE-GPL-3.0",
                    "LICENSE-PERSONAL.md",
                    "LICENSE-SCOPE.json",
                    "THIRD_PARTY_NOTICES.md",
                    "v2/FIRST_RUN.md",
                }
                <= set(z.namelist())
            )
            self.assertEqual(z.read("v2/Start-V2.cmd"), b"content\r\n")
            self.assertNotIn(b"not for sharing", self.out.read_bytes())
        for name in pack.FILES:
            (self.root / name).write_bytes(b"content\r\n")
        second = self.root / "next.zip"
        pack.build(second, self.root)
        self.assertEqual(self.out.read_bytes(), second.read_bytes())

    def test_missing_linked_and_empty(self):
        license_file = self.root / "LICENSE"
        license_file.unlink()
        with self.assertRaises(FileNotFoundError):
            pack.build(self.out, self.root)
        license_file.touch()
        with self.assertRaises(ValueError):
            pack.build(self.out, self.root)
        license_file.write_bytes(b"linked")
        (self.root / "alias").hardlink_to(license_file)
        with self.assertRaises(ValueError):
            pack.build(self.out, self.root)
        self.assertFalse(self.out.exists())

    def test_no_overwrite(self):
        self.out.parent.mkdir()
        checksum = self.out.with_suffix(".zip.sha256")
        checksum.write_bytes(b"existing")
        with self.assertRaises(FileExistsError):
            pack.build(self.out, self.root)
        self.assertEqual(checksum.read_bytes(), b"existing")
        self.assertFalse(self.out.exists())
        self.out.write_bytes(b"original archive")
        with self.assertRaises(FileExistsError):
            pack.build(self.out, self.root)
        self.assertEqual(self.out.read_bytes(), b"original archive")

    def test_reject_path(self):
        for bad in (
            "../escape.py",
            "/root.py",
            "v2/other.py",
            "v2\\escaped.py",
            "C:/file.py",
        ):
            stream = io.BytesIO()
            with zipfile.ZipFile(stream, "w") as z:
                z.writestr(bad, b"one")
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                pack.inspect_zip(stream.getvalue())

    def test_tamper(self):
        pack.build(self.out, self.root)
        side = self.out.with_suffix(".zip.sha256")
        expected = side.read_bytes()
        side.write_bytes(b"tampered")
        with self.assertRaises(ValueError):
            pack.verify(self.out)
        side.write_bytes(expected)
        replacement = io.BytesIO()
        with (
            zipfile.ZipFile(self.out) as z,
            zipfile.ZipFile(replacement, "w") as archive,
        ):
            for item in z.infolist():
                archive.writestr(
                    item, b"changed" if item.filename == "LICENSE" else z.read(item)
                )
        raw = replacement.getvalue()
        self.out.write_bytes(raw)
        side.write_bytes(pack.checksum(self.out, raw))
        with self.assertRaisesRegex(ValueError, "manifest"):
            pack.verify(self.out)
