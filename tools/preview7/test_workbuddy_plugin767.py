"""Offline plugin packaging and version-specific menu evidence."""
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import workbuddy_plugin767 as plugin
import test_workbuddy_native_plugin as fixtures
from test_workbuddy_load_diagnosis import START, FULL, line
from workbuddy_load_diagnosis import diagnose


class Plugin767(unittest.TestCase):
    def setUp(self):
        fixtures.NativePlugin.setUp(self)
        if not str(self.home).isascii():
            self.skipTest("ASCII job storage required")
        for module in ("workbuddy_profile663", "workbuddy_pulley663", "workbuddy_shell663",
                       "sketch_constraints66", "workbuddy_cut66", "workbuddy_surface66"):
            (self.package / "v2" / (module + ".py")).touch()
        direct = plugin.direct
        self.enterContext(patch.object(direct, "runtime_files", return_value={
            direct.EXE: b"runtime", direct.PTH: b"local", direct.CFG: b"cfg"}))

    def test_only_runtime_gains_reviewed_modeling(self):
        old = plugin.direct.render(self.package, self.root)
        current = plugin.render(self.package, self.root)
        self.assertEqual(json.loads(old[plugin.MANIFEST])["version"], "0.7.64")
        self.assertEqual(json.loads(current[plugin.MANIFEST])["version"], "0.7.67")
        before = json.loads(old["mcp.json"])["mcpServers"]
        after = json.loads(current["mcp.json"])["mcpServers"]
        before["nxak2-runtime"]["args"].extend(["--legacy-model", "--constraints"])
        self.assertEqual(before, after)
        self.assertIn("nx_legacy_shell", current[plugin.direct.full.SKILL].decode())
        self.assertIn("45", current["README.md"].decode())
        out = self.base / "plugin"
        plugin.build(out, current)
        plugin.verify(out / plugin.NAME, current)

    def test_no_build_with_missing_engine_component(self):
        (self.package / "v2/workbuddy_shell663.py").unlink()
        with self.assertRaises(FileNotFoundError):
            plugin.render(self.package, self.root)

    def test_legacy_engine_not_accepted(self):
        with patch.object(plugin, "_check_pinned") as check:
            plugin.checked_sources(self.package, self.base / "rc5.zip")
            check.assert_called_once_with(self.package, self.base / "rc5.zip", plugin.ENGINE)
            self.assertNotEqual(plugin.ENGINE, plugin.direct.native.ENGINE)

    def test_legacy_counts_are_not_new_evidence(self):
        target = FULL[:1] + [line("runtime", 45)] + FULL[2:]
        self.assertEqual(diagnose(FULL, START, version=plugin.VERSION)["mismatched"], ["nxak2-runtime"])
        self.assertEqual(diagnose(target, START, version=plugin.VERSION)["state"], "catalog_complete")
        self.assertEqual(diagnose(target, START)["state"], "catalog_partial")
        self.assertEqual(diagnose(FULL, START)["state"], "catalog_complete")
        with self.assertRaises(ValueError):
            diagnose(target, START, version="unknown")
