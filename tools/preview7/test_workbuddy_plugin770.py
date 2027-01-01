"""Regression tests for the opt-in fourth local connector."""
import json
from pathlib import Path
import sys
import unittest
sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_workbuddy_plugin767 as fixtures
import workbuddy_plugin770 as plugin


class Plugin770(unittest.TestCase):
    def setUp(self):
        fixtures.Plugin767.setUp(self)
        (self.package / "v2/live_agent68.py").touch()

    def test_fixed_identity_and_four_menus(self):
        files = plugin.render(self.package, self.root)
        manifest = json.loads(files[plugin.MANIFEST])
        self.assertEqual(manifest["version"], "0.7.75")
        self.assertEqual(manifest["name"], plugin.NAME)
        connectors = manifest["extensions"]["ai.workbuddy"]["connectors"]
        servers = json.loads(files["mcp.json"])["mcpServers"]
        self.assertEqual(len(servers), 4)
        self.assertCountEqual([c["id"] for c in connectors], [plugin.NAME+"."+k for k in servers])
        for name in ["nxak2-live", "nxak2-background"]:
            args = servers[name]["args"]
            self.assertIn("--jobs-home", args)
            self.assertNotIn("USERPROFILE", servers[name]["env"])
        self.assertIn("--loader", servers["nxak2-live"]["args"])
        self.assertIn("--store", servers["nxak2-live"]["args"])
        self.assertNotIn("--root", servers["nxak2-live"]["args"])
        self.assertIn("array_plate", files[plugin.direct.full.SKILL].decode())
        self.assertIn((self.package.parent / "background-home/.nxak-v2/jobs").as_posix(),
                      files[plugin.direct.full.SKILL].decode())
        self.assertNotIn("拒绝减重孔", files[plugin.direct.full.SKILL].decode())
        plugin.direct.build(self.base / "plugin", files)

    def test_diagnostic_requires_live_in_current_session(self):
        from test_workbuddy_load_diagnosis import line, START, diagnose
        rows = [line("api", 7), line("runtime", 45), line("background", 7)]
        self.assertEqual(diagnose(rows, START, version="0.7.72")["missing"], ["nxak2-live"])
        rows.append(line("live", 7))
        self.assertTrue(diagnose(rows, START, version="0.7.68")["menu_matches"])
        self.assertTrue(diagnose(rows, START, version="0.7.72")["menu_matches"])
        self.assertFalse(diagnose(rows, START, version="0.7.67")["menu_matches"])

    def test_missing_live_entry(self):
        (self.package / "v2/live_agent68.py").unlink()
        with self.assertRaises(FileNotFoundError):
            plugin.render(self.package, self.root)
