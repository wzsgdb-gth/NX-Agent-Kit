"""No NX execution. Discovery rows and installation files are synthetic."""
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import compat_inventory as inventory


class Inventory(unittest.TestCase):
    def setUp(self):
        self.base = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.a = self.base / "测试 NX"
        self.b = self.base / "NX-2"
        self.paths = ("NXBIN/ugraf.exe", "NXBIN/run_journal.exe", "NXBIN/managed/NXOpen.dll",
                      "NXBIN/managed/NXOpen.UF.dll", "NXBIN/managed/NXOpen.Utilities.dll",
                      "NXBIN/python37.dll", "NXBIN/python/NXOpen.pyd", "NXBIN/python/python37.zip",
                      "NXBIN/python/Lib/mod.py")
        for root in [self.a, self.b]:
            for name in self.paths:
                path = root / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(b"sample")
        self.row = dict(root=str(self.a), product_version="1872.1500",
                        executable=str(self.a / self.paths[0]), runner_present=True)
        self.other = dict(self.row, root=str(self.b), executable=str(self.b / self.paths[0]))
        self.detect = self.enterContext(patch.object(inventory, "_discover", return_value=[self.row]))

    def test_explicit_and_auto(self):
        self.detect.return_value = [self.other, self.row]
        a, b = inventory.scan([self.a, self.b])
        self.detect.assert_called_once_with([self.a, self.b])
        self.assertEqual(set(a), {"root", "version", "runner_present", "fingerprint"})
        self.assertRegex(a["fingerprint"], r"^[a-f0-9]{64}$")
        self.assertNotEqual(a["fingerprint"], b["fingerprint"])
        self.assertCountEqual(inventory.scan([]), [a, b])
        self.detect.assert_called_with([])
        self.detect.return_value = []
        self.assertEqual(inventory.scan([]), [])
        with self.assertRaises(ValueError):
            inventory.scan([self.a])

    def test_changed_runtime(self):
        previous = inventory.scan([self.a])
        for name in self.paths:
            with self.subTest(name=name):
                (self.a / name).write_bytes(b"change")
                updated = inventory.scan([self.a])
                self.assertNotEqual(previous, updated)
                previous = updated
        self.row.update(product_version="1872.1600")
        self.assertNotEqual(previous, inventory.scan([self.a]))
        (self.a / self.paths[1]).unlink()
        self.row.update(runner_present=False)
        self.assertFalse(inventory.scan([self.a])[0]["runner_present"])

    def test_runner_locations_and_evidence(self):
        first, = inventory.scan([self.a])
        primary = self.a / "NXBIN/run_journal.exe"
        legacy = self.a / "UGII/run_journal.exe"
        legacy.parent.mkdir()
        legacy.write_bytes(primary.read_bytes())
        both, = inventory.scan([self.a])
        self.assertIs(both["runner_present"], True)
        self.assertNotEqual(first["fingerprint"], both["fingerprint"])
        primary.unlink()
        only, = inventory.scan([self.a])
        self.assertIs(only["runner_present"], True)
        self.assertNotEqual(first["fingerprint"], only["fingerprint"])
        self.assertNotEqual(both["fingerprint"], only["fingerprint"])
        legacy.write_bytes(b"change")
        self.assertNotEqual(only, inventory.scan([self.a])[0])
        self.row["runner_present"] = False
        with self.assertRaises(ValueError):
            inventory.scan([self.a])
        self.row["runner_present"] = True
        legacy.unlink()
        with self.assertRaises(ValueError):
            inventory.scan([self.a])

    def test_runner_appears_during_scan(self):
        legacy = self.a / "UGII/run_journal.exe"
        legacy.parent.mkdir()
        original = inventory._files

        def files(root):
            yield from original(root)
            if not legacy.exists():
                legacy.write_bytes(b"late")

        with patch.object(inventory, "_files", files), self.assertRaises(ValueError):
            inventory.scan([self.a])

    def test_reject_invalid_or_mismatched(self):
        for roots in (None, [Path("relative")], [self.b], [self.a, self.b], [self.base/"absent"]):
            with self.assertRaises(ValueError):
                inventory.scan(roots)
        for patch_row in (dict(product_version=""), dict(executable=str(self.a / self.paths[1])),
                          dict(runner_present=False), dict(runner_present=1)):
            self.detect.return_value = [dict(self.row, **patch_row)]
            with self.assertRaises(ValueError):
                inventory.scan([self.a])
        self.detect.return_value = [self.row]
        (self.a / self.paths[0]).unlink()
        with self.assertRaises(ValueError):
            inventory.scan([self.a])

    def test_discovery_parameters(self):
        self.detect.return_value = []
        with patch.dict(os.environ, SystemRoot="C:/Windows", SPLM_LICENSE_SERVER="synthetic"):
            with patch.object(inventory.subprocess, "run") as run:
                run.return_value.stdout = b'{"schema":1,"installations":[]}'
                original_discovery([self.a, self.b])
                env = run.call_args.kwargs["env"]
                self.assertEqual(json.loads(env["NXAK_SCAN_ROOTS"]), [str(self.a), str(self.b)])
                self.assertNotIn("SPLM_LICENSE_SERVER", env)


original_discovery = inventory._discover

if __name__ == "__main__":
    unittest.main()
