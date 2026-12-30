"""Canonical subset archives must not weaken or mutate the full release contract."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
import zipfile

import package_v2 as pack


class PackageSubset(TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory())).resolve()
        self.files = ("LICENSE", "v2/README.md", "v2/Start-V2.cmd")
        for name in self.files:
            target = self.root / name
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(b"sample\r\n")
        self.out = self.root / "kit.zip"

    def test_canonical_inputs_only(self):
        invalid = (
            None, (), list(self.files), "LICENSE", (Path("LICENSE"),),
            (None,), ([],), self.files[::-1], ("LICENSE", "LICENSE"),
            ("../LICENSE",), ("license",), (pack.MANIFEST,), ("v2/secret.py",),
            ("LICENSE", "v2/README.md", "v2/secret.py"),
        )
        for files in invalid:
            for function, args in (
                (pack._build, (self.out, self.root)),
                (pack._verify, (self.out,)),
                (pack._inspect_zip, (b"not a zip",)),
                (pack._encode, ({},)),
            ):
                with self.subTest(files=files, function=function.__name__):
                    with self.assertRaisesRegex(ValueError, "invalid package file selection"):
                        function(*args, files)
                    self.assertFalse(self.out.exists())

    def test_strict_subset_and_full_verification(self):
        info = pack._build(self.out, self.root, self.files)
        self.assertEqual(info, pack._verify(self.out, self.files))
        self.assertEqual(info["files"], len(self.files))
        with zipfile.ZipFile(self.out) as archive:
            self.assertEqual(archive.namelist(), [*self.files, pack.MANIFEST])
            self.assertEqual(archive.read("v2/README.md"), b"sample\n")
            self.assertEqual(archive.read("v2/Start-V2.cmd"), b"sample\r\n")
        with self.assertRaises(ValueError):
            pack._verify(self.out, self.files[:-1])
        with self.assertRaises(ValueError):
            pack.verify(self.out)
        with self.assertRaises(ValueError):
            pack.inspect_zip(self.out.read_bytes())
        with self.assertRaises(FileExistsError):
            pack._build(self.out, self.root, self.files)
        self.assertEqual(info, pack._verify(self.out, self.files))

    def test_reproducibility_and_sidecar(self):
        pack._build(self.out, self.root, self.files)
        other = self.root / "second.zip"
        for name in self.files:
            (self.root / name).write_bytes(b"sample\n")
        pack._build(other, self.root, self.files)
        self.assertEqual(self.out.read_bytes(), other.read_bytes())
        other.with_suffix(".zip.sha256").write_bytes(b"wrong")
        with self.assertRaisesRegex(ValueError, "sidecar"):
            pack._verify(other, self.files)

    def test_parallel_subsets_do_not_change_full_manifest(self):
        original = pack.FILES
        payloads = {name: b"example" for name in original}
        expected = pack.encode(payloads)
        jobs = (self.files, original, self.files[:1], original, self.files[1:])
        with ThreadPoolExecutor(max_workers=3) as pool:
            archives = list(pool.map(lambda files: pack._encode(payloads, files), jobs))
        for files, data in zip(jobs, archives, strict=True):
            self.assertEqual(pack._inspect_zip(data, files)["files"], len(files))
            if files == original:
                self.assertEqual(expected, data)
            else:
                with self.assertRaises(ValueError):
                    pack.inspect_zip(data)
        self.assertIs(pack.FILES, original)
        self.assertEqual(expected, pack.encode(payloads))
