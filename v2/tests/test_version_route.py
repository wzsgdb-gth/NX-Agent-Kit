import os
from pathlib import Path
from unittest import TestCase
from unittest.mock import patch

import adapt
import nx_process


class VersionRoute(TestCase):
    def test_route(self):
        roots = [Path("NX2612"), Path("other"), Path("third")]
        builds = dict(zip(roots, [None, "2612.1700.0.0", "1872.1500.0.0"]))
        with patch.object(adapt, "discover", return_value=roots), patch.object(
                adapt.dc_mcp, "scan", side_effect=lambda paths: [{"build": builds[paths[0]]}]):
            self.assertEqual(adapt.select_build("2612"), roots[1])
            self.assertEqual(adapt.select_build("1872.1500"), roots[2])
            for bad in ("261", "", "2612.*", "12", None):
                with self.assertRaises(ValueError):
                    adapt.select_build(bad)
            builds[roots[0]] = "2612.1800.0.0"
            with self.assertRaises(ValueError):
                adapt.select_build("2612")
            self.assertEqual(adapt.select_build("2612.1700"), roots[1])

    def test_refresh_scope(self):
        with patch.dict(os.environ, {}, clear=True), patch.object(nx_process, "_configured", return_value="current"):
            self.assertEqual(nx_process._use_windows_settings(Path("current")), os.name == "nt")
            self.assertFalse(nx_process._use_windows_settings(Path("other")))
            for key in ("NXAK_KEEP_PROCESS_LICENSE", "UGII_ROOT_DIR", "UGII_BASE_DIR"):
                with patch.dict(os.environ, {key: "1"}):
                    self.assertFalse(nx_process._use_windows_settings(Path("current")))
