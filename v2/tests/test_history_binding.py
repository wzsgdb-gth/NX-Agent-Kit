"""Byte-level historical code checks. No archived file may execute."""
import hashlib
import os
from pathlib import Path
import shutil
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

V2 = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(V2), str(V2.parent / "tools/preview2")]
import history_binding as binding


class HistoryBinding(unittest.TestCase):
    def setUp(self):
        self.old = Path(self.enterContext(TemporaryDirectory())).resolve()
        for name in binding._BOUND:
            target = self.old / name
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(V2.parent / name, target)
        self.model = self.old / "v2/model.py"
        self.model.write_bytes(b"raise AssertionError('never execute an archive')\n")
        self.code = {name: hashlib.sha256((self.old / "v2" / name).read_bytes()).hexdigest()
                     for name in ("model.py", "dispatch_receipt.py")}
        self.enterContext(patch("subprocess.Popen", side_effect=AssertionError("offline only")))

    def test_entry_only_change(self):
        self.assertTrue(binding.compatible(self.old, self.code))
        self.model.write_bytes(b"changed")
        self.assertFalse(binding.compatible(self.old, self.code))

    def test_claim_must_bind_both_files(self):
        for bad in (None, {}, {**self.code, "other.py": "a"*64},
                    {**self.code, "model.py": None}, {**self.code, "dispatch_receipt.py": "0"*64}):
            self.assertFalse(binding.compatible(self.old, bad))
        receipt = self.old / "v2/dispatch_receipt.py"
        receipt.write_bytes(receipt.read_bytes()+b"\n")
        self.code["dispatch_receipt.py"] = hashlib.sha256(receipt.read_bytes()).hexdigest()
        self.assertFalse(binding.compatible(self.old, self.code))

    def test_every_bound_file_byte_exact(self):
        for name in binding._BOUND:
            with self.subTest(name=name):
                path = self.old / name
                raw = path.read_bytes()
                path.write_bytes(raw+b"\r\n")
                self.assertFalse(binding.compatible(self.old, self.code))
                path.write_bytes(raw)

    def test_missing_relative_and_hardlinked(self):
        self.assertFalse(binding.compatible(Path("."), self.code))
        self.assertFalse(binding.compatible(self.old / "missing", self.code))
        os.link(self.model, self.old / "other")
        self.assertFalse(binding.compatible(self.old, self.code))
        self.model.unlink()
        self.assertFalse(binding.compatible(self.old, self.code))

    def test_manifest_matches_actual_background_binding(self):
        import dispatch

        install = self.old / "fixture"
        binary = install / "NXBIN/ugraf.exe"
        binary.parent.mkdir(parents=True)
        binary.touch()
        (binary.parent / "run_journal.exe").write_bytes(b"offline runner")
        touched = set()

        def snapshot(path):
            if not path.is_relative_to(install):
                touched.add(path.relative_to(V2.parent).as_posix())
            return ("a"*64,)

        row = dict(root=str(install), fingerprint="a"*64, runner_present=True)
        with patch.object(dispatch, "_snapshot", snapshot), patch.object(
            dispatch.compat_inventory, "scan", return_value=[row]
        ):
            dispatch.installation(install, "background")
        self.assertEqual(touched | {"v2/dispatch_receipt.py"}, set(binding._BOUND))


if __name__ == "__main__":
    unittest.main()
