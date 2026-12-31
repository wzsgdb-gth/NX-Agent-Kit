"""Regression tests for the WorkBuddy direct launch profile. No UG or client required."""
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import workbuddy_python_plugin as direct
import test_workbuddy_native_plugin as fixtures


class DirectPlugin(unittest.TestCase):
    setUp = fixtures.NativePlugin.setUp

    def render(self):
        if not str(self.home).isascii():
            self.skipTest("ASCII job storage required")
        with patch.object(direct, "runtime_files", return_value={
                direct.EXE: bytes(270104), direct.PTH: b"local", direct.CFG: b"cfg"}):
            return direct.render(self.package, self.root)

    def test_config_has_direct_roles_and_no_shell(self):
        files = self.render()
        servers = json.loads(files["mcp.json"])["mcpServers"]
        manifest = json.loads(files[direct.MANIFEST])
        self.assertEqual(manifest["version"], direct.VERSION)
        connectors = manifest["extensions"]["ai.workbuddy"]["connectors"]
        self.assertEqual(set(servers), {x["name"] for x in connectors})
        self.assertEqual(len(servers), 3)
        for key, item in servers.items():
            self.assertEqual(item["command"], "./" + direct.EXE)
            self.assertEqual(item["args"][:2], ["-I", "-B"])
            self.assertTrue(Path(item["args"][2]).is_absolute())
            self.assertIn(str(self.root), item["args"])
            if key == "nxak2-background":
                self.assertEqual(item["args"][3], "background")
                self.assertEqual(item["env"]["USERPROFILE"], str(self.home))
            else:
                self.assertEqual(item["env"], {})
        self.assertEqual(servers["nxak2-runtime"]["args"][5:], direct.full.FLAGS)

    def test_build_and_installed_copy(self):
        files = self.render()
        out = self.base / "plugin 中文"
        direct.build(out, files)
        folder = out / direct.NAME
        marker = folder / ".in_use"
        marker.mkdir()
        (marker / "123").touch()
        direct.verify(folder, files, installed=True)
        with self.assertRaises(ValueError):
            direct.verify(folder, files)
        (folder / direct.PTH).write_bytes(b"other")
        with self.assertRaises(ValueError):
            direct.verify(folder, files, installed=True)

    def test_runtime_requires_matching_interpreter(self):
        with self.assertRaises(ValueError):
            direct.runtime_files(self.package)

    def test_reject_unexpected_bundle_file(self):
        with self.assertRaises(ValueError):
            direct.build(self.base / "out", dict(self.render(), extra=b"extra"))

    def test_auto_installation_detects_actual_cache_and_refuses_redirect(self):
        import json
        from workbuddy_load_diagnosis import installation
        files = self.render()
        plugins = self.base / "plugins"
        parent = plugins / "cache/workbuddy-plugins-local" / direct.NAME
        parent.mkdir(parents=True)
        out = parent / direct.VERSION
        direct.build(out, files)
        cache = out / direct.NAME
        # Reproduce the installed cache layout in the temporary fixture.
        for path in cache.iterdir():
            path.rename(out / path.name)
        cache.rmdir()
        row = dict(version=direct.VERSION, scope="user", installPath=str(out),
                   lastUpdated="2026-12-31T05:31:52.139Z")
        index = {"plugins": {direct.NAME + "@workbuddy-plugins-local": [row]}}
        def save():
            (plugins / "installed_plugins.json").write_text(json.dumps(index), encoding="utf8")
        save()
        since, result = installation(self.base)
        self.assertIsNone(since.tzinfo)
        self.assertTrue(result["direct_python"])
        row["installPath"] = str(self.base)
        save()
        with self.assertRaises(ValueError):
            installation(self.base)
        row["version"] = "../"
        save()
        with self.assertRaises(ValueError):
            installation(self.base)
