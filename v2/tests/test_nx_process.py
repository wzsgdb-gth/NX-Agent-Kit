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

    def test_refresh_only_for_selected_windows_install(self):
        def configured(key="SPLM_LICENSE_SERVER"):
            return str(self.root) if key == "UGII_BASE_DIR" else "current"
        with patch.dict(os.environ, {"SPLM_LICENSE_SERVER": "previous"}, clear=True), patch.object(
                nx_process, "_configured", side_effect=configured):
            self.assertFalse(nx_process._use_windows_settings(self.root.parent / "other"))
            child = nx_process.environment(self.root, self.job)
            self.assertEqual(child["SPLM_LICENSE_SERVER"], "current" if os.name == "nt" else "previous")
            self.assertEqual(os.environ["SPLM_LICENSE_SERVER"], "previous")
            os.environ["NXAK_KEEP_PROCESS_LICENSE"] = "1"
            self.assertFalse(nx_process._use_windows_settings(self.root))

    def test_minimal_parent(self):
        with patch.dict(os.environ, SPLM_LICENSE_SERVER=""), patch.object(nx_process, "_configured", return_value="local"):
            self.assertEqual(nx_process.environment(self.root, self.job)["SPLM_LICENSE_SERVER"], "local")
        with self.assertRaises(ValueError):
            nx_process.environment(self.root, self.root)

    def test_only_selected_installation_precedes_non_nx_paths(self):
        for name in ("NXBIN", "UGII"):
            (self.root / name).mkdir()
        keep = [str(self.job / "UGII-tools"), str(self.job / "Common Files")]
        inherited = os.pathsep.join([
            *keep, '"Other/ugii"', "Other/NxBin/managed_core", "Else\\NXBIN\\python",
            str(self.root / "NXBIN"), "%UGII_ROOT_DIR%", "", "%UGII_BASE_DIR%/more"
        ])
        with patch.dict(os.environ, PATH=inherited, UGS_LICENSE_SERVER="legacy", LM_LICENSE_FILE="fallback"):
            child = nx_process.environment(self.root, self.job)
            self.assertEqual(os.environ["PATH"], inherited)
        self.assertEqual(child["PATH"].split(os.pathsep),
                         [str(self.root / "NXBIN"), str(self.root / "UGII"), *keep])
        self.assertEqual(child["UGS_LICENSE_SERVER"], "legacy")
        self.assertEqual(child["LM_LICENSE_FILE"], "fallback")

    def test_legacy_ugii_only(self):
        (self.root / "UGII").mkdir()
        self.assertEqual(nx_process._job_path(self.root, "Other/NXBIN"), str(self.root / "UGII"))
