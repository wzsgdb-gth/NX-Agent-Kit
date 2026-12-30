import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import adapt
import local_check as lc


class LocalCheck(unittest.TestCase):
    def setUp(self):
        folder = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.root = folder / "NX"
        (self.root / "NXBIN").mkdir(parents=True)
        (self.root / "NXBIN/ugraf.exe").touch()
        self.row = dict(root=str(self.root), runner_present=True, version="1872.1500",
                        fingerprint="a" * 64)
        self.out = folder / "results"
        self.scan = self.enterContext(patch.object(lc.compat_inventory, "scan", return_value=[self.row]))

    def test_selection(self):
        self.assertEqual(lc.choose(None), self.row)
        self.scan.return_value = [self.row, dict(self.row, version="other")]
        with self.assertRaises(ValueError):
            lc.choose(None)
        self.scan.return_value = [self.row]
        with self.assertRaises(ValueError):
            lc.choose(self.root.parent)

    def test_missing_signatures(self):
        report = dict(installation_id=lc.repair.identity(self.root), embedded_python="3.7.1",
                      methods={name: {"status": "unavailable"} for name in lc.repair.METHODS})
        self.assertEqual(lc.validate(json.dumps(report), self.root), report)
        with patch.object(lc, "collect", return_value=report), patch("binding_trial.trial") as trial:
            result = lc.run("signatures", self.row, self.out)
            self.assertEqual(result["status"], "blocked")
            trial.assert_not_called()
        report["methods"].pop(lc.repair.METHODS[0])
        with self.assertRaises(ValueError):
            lc.validate(json.dumps(report), self.root)

    def test_no_overwrite_or_runtime_folder(self):
        self.out.mkdir()
        with patch.object(lc, "collect") as launch:
            for folder in (self.out, self.root / "output"):
                with self.assertRaises(ValueError):
                    lc.run("signatures", self.row, folder)
            launch.assert_not_called()

    def setup_profile(self):
        def save(root, path):
            lc.write(path, adapt.config(root))
            return {"ok": True}
        with patch("manager_check.check", side_effect=save):
            lc.run("setup", self.row, self.out)

    def test_detect_config_and_code_drift(self):
        self.setup_profile()
        with patch.object(lc.subprocess, "run", side_effect=AssertionError):
            self.assertEqual(lc.review(self.row, self.out)["status"], "matched")
            with patch.object(lc, "implementation", return_value="different"):
                self.assertEqual(lc.review(self.row, self.out)["reasons"], ["service_code_or_python_changed"])
            (self.out / "nxak2.local.json").write_bytes(b"{}")
            self.assertEqual(lc.review(self.row, self.out)["reasons"], ["configuration_changed"])

    def test_same_path_upgrade(self):
        self.setup_profile()
        changed = dict(self.row, fingerprint="b" * 64)
        self.scan.return_value = [changed]
        self.assertEqual(lc.review(changed, self.out)["reasons"], ["installation_changed"])
        with self.assertRaisesRegex(ValueError, "installation_changed"):
            lc.assert_same(self.row)

    def test_method_cannot_be_substituted(self):
        report = dict(installation_id=lc.repair.identity(self.root), embedded_python="3.7.1",
                      methods={name: {"status": "unavailable"} for name in lc.repair.METHODS})
        report["methods"][lc.repair.METHODS[0]] = dict(
            status="valid", evidence={"method": lc.repair.METHODS[1]})
        with self.assertRaises(ValueError):
            lc.validate(json.dumps(report), self.root)
