import os
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

import nx_process


class ChildEnvironment(TestCase):
    def setUp(self):
        base = Path(self.enterContext(TemporaryDirectory())).resolve()
        self.root = base / "NX 1872"
        self.job = base / "job"
        self.root.mkdir()
        self.job.mkdir()

    def test_private_job(self):
        with patch.dict(os.environ, {"UGII_BASE_DIR":"old", "PYTHONPATH":"other", "NXAK_V1_ROOT":"old",
                                     "SPLM_LICENSE_SERVER":"configured", "UNRELATED_DATA":"ignored"}):
            with patch.object(nx_process, "_configured", side_effect=AssertionError()):
                child = nx_process.environment(self.root, self.job)
            self.assertEqual(os.environ["UGII_BASE_DIR"], "old")
        self.assertEqual(child["UGII_BASE_DIR"], str(self.root))
        self.assertEqual(child["SPLM_LICENSE_SERVER"], "configured")
        self.assertEqual(child["TEMP"], child["TMP"])
        self.assertTrue(Path(child["TMP"]).is_relative_to(self.job))
        self.assertFalse({"NXAK_V1_ROOT","PYTHONPATH","UNRELATED_DATA"} & child.keys())

    def test_minimal_parent(self):
        with patch.dict(os.environ, SPLM_LICENSE_SERVER=""), patch.object(nx_process, "_configured", return_value="local"):
            self.assertEqual(nx_process.environment(self.root, self.job)["SPLM_LICENSE_SERVER"], "local")
        with self.assertRaises(ValueError):
            nx_process.environment(self.root, self.root)
