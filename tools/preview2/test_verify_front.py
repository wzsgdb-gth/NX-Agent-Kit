"""The prebuilt preview must be pinned and staged without recompiling it."""
import hashlib
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import verify_front as verifier


class Prebuilt(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory())).resolve()
        self.folder = self.root / "host"
        self.folder.mkdir()
        self.dll = self.root / verifier.PREVIEW_DLL
        self.raw = b"fixture only"
        self.dll.write_bytes(self.raw)
        self.digest = hashlib.sha256(self.raw).hexdigest()
        self.enterContext(patch.dict(os.environ, WINDIR=str(self.root)))
        self.run = self.enterContext(patch.object(subprocess, "run"))
        self.launch = self.enterContext(patch.object(subprocess, "Popen"))

    def compile(self):
        return verifier.compile_host(self.root, self.folder, preview_dll=self.dll,
                                     preview_sha256=self.digest.upper())

    def test_compile_only_host(self):
        self.assertEqual(self.compile(), self.folder / "TestHost.exe")
        self.run.assert_called_once()
        staged = self.folder / self.dll.name
        args = self.run.call_args.args[0]
        self.assertIn("/r:" + str(staged), args)
        self.assertEqual(args[-1].name, "TestHost.cs")
        self.assertNotIn("/target:library", args)
        self.assertEqual(staged.read_bytes(), self.raw)
        self.assertEqual(self.dll.read_bytes(), self.raw)

    def test_bad_binding_never_compiles(self):
        wrong = self.root / "NxakTestWriter.dll"
        wrong.write_bytes(self.raw)
        for dll, digest in [(None, self.digest), (self.dll, None), (self.dll, "0"*64),
                            (self.dll, self.digest[:-1]), (Path(self.dll.name), self.digest),
                            (wrong, self.digest)]:
            with self.assertRaises(ValueError):
                verifier.compile_host(self.root, self.folder, preview_dll=dll, preview_sha256=digest)
        self.run.assert_not_called()
        self.assertEqual(list(self.folder.iterdir()), [])

    def test_no_overwrite(self):
        for target in (self.folder / self.dll.name, self.folder / "TestHost.exe"):
            target.write_bytes(b"existing")
            with self.assertRaises(ValueError):
                self.compile()
            self.assertEqual(target.read_bytes(), b"existing")
            target.unlink()
        self.run.assert_not_called()

    def test_no_fallback_on_compiler_failure(self):
        self.run.side_effect = subprocess.CalledProcessError(1, "fixture")
        with self.assertRaises(subprocess.CalledProcessError):
            self.compile()
        self.run.assert_called_once()

    def test_changed_staged_dll_never_runs(self):
        def tamper(*args, **kwargs):
            (self.folder / self.dll.name).write_bytes(b"different")
        self.run.side_effect = tamper
        with self.assertRaises(ValueError):
            verifier.verify(self.root, "normal", self.folder,
                            preview_dll=self.dll, preview_sha256=self.digest)
        self.launch.assert_not_called()

    def test_cli_requires_pair_and_package(self):
        for extra in (["--preview-sha256", self.digest], ["--preview-dll", str(self.dll)],
                      ["--preview-dll", str(self.dll), "--preview-sha256", self.digest]):
            with patch.object(sys, "argv", ["verify", "--root", str(self.root), *extra]), \
                    patch.object(sys, "stderr"), self.assertRaises(SystemExit) as exc:
                verifier.main()
            self.assertEqual(exc.exception.code, 2)
        self.run.assert_not_called()
        self.launch.assert_not_called()


if __name__ == "__main__":
    unittest.main()
