import os
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

import core_gate as gate
import core_launch as launch


class GateTests(TestCase):
    def test_summary_requires_a_successful_suite(self):
        self.assertEqual(gate.test_summary("Ran 4 tests in 1.02s\n\nOK (skipped=1)\n"),
                         {"total": 4, "skipped": 1})
        for log in ("", "Ran 0 tests in 0s\nOK", "Ran 2 tests in 0s\nOK (skipped=2)",
                    "Ran 2 tests in 0s\nFAILED (errors=1)", "Ran 1 test in 1s\nOK\nerror"):
            with self.assertRaises(ValueError):
                gate.test_summary(log)

    def test_environment_isolates_settings(self):
        with patch.dict(os.environ, PYTHONPATH="old", UGII_BASE_DIR="old", NXAK_BLOCK_JOB="old"):
            clean = gate.clean_env(Path("isolated"))
        self.assertFalse({"PYTHONPATH", "UGII_BASE_DIR", "NXAK_BLOCK_JOB"} & clean.keys())
        self.assertEqual(clean["USERPROFILE"], "isolated")

    def test_verified_launcher(self):
        with TemporaryDirectory() as tmp:
            folder = Path(tmp).resolve()
            base = folder / "store/v2"
            base.mkdir(parents=True)
            (base / "serve.py").touch()
            store = base.parent
            with patch.object(launch.core_versions, "active_root", return_value=base):
                for role in launch.SERVICES:
                    cmd = launch.command(store, role, folder)
                    self.assertEqual(cmd, [str(base / "serve.py"), role, "--root", str(folder)])
                for role, db in (("other", None), ("api", base / "data"), ("runtime", folder)):
                    with self.assertRaises(ValueError):
                        launch.command(store, role, folder, db)
            with self.assertRaises((OSError, ValueError)):
                launch.command(store, "runtime", folder)
