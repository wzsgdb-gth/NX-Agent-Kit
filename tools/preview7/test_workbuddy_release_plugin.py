"""Offline regression for the machine-local WorkBuddy release candidate."""
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
import zipfile

sys.path.insert(0, str(Path(__file__).resolve().parent))
import workbuddy_release_plugin as plugin


class ReleasePlugin(unittest.TestCase):
    def setUp(self):
        self.base = Path(self.enterContext(TemporaryDirectory())).resolve()
        self.package = self.base / "本地 & V2"
        self.root = self.base / "NX & UG"
        (self.root / "NXBIN").mkdir(parents=True)
        (self.root / "NXBIN/ugraf.exe").touch()
        (self.package / "v2").mkdir(parents=True)
        for role in plugin.wb.ROLES:
            (self.package / "v2" / f"workbuddy_{role}.py").touch()
        self.files = plugin.render(self.package, self.root, plugin.VERSIONS[0])

    def test_roles_and_upgrade(self):
        for version in plugin.VERSIONS:
            files = plugin.render(self.package, self.root, version)
            manifest = json.loads(files[".codebuddy-plugin/plugin.json"])
            self.assertEqual(manifest["version"], version)
            self.assertEqual(manifest["name"], "nx-agent-kit-v2")
            ext = manifest["extensions"]["ai.workbuddy"]
            items = json.loads(files["mcp.json"])["mcpServers"]
            self.assertEqual(set(items), {"nxak2-api", "nxak2-runtime"})
            self.assertEqual({c["id"] for c in ext["connectors"]},
                             {plugin.NAME + "." + key for key in items})
            for role, method in plugin.wb.ROLES.items():
                config = items["nxak2-" + role]
                self.assertEqual(config["command"], "powershell.exe")
                self.assertEqual(config["cwd"], "${PLUGIN_ROOT}")
                self.assertEqual(config["args"][:-1], ["-NoLogo", "-NoProfile", "-NonInteractive", "-Command"])
                self.assertEqual(config["args"][-1],
                                 "& $env:NXAK_V2_PYTHON -I -B $env:NXAK_V2_ENTRY --root "
                                 "$env:NXAK_V2_ROOT --only " + method + "; exit $LASTEXITCODE")
                self.assertEqual(config["env"]["NXAK_PLUGIN_VERSION"], version)
                self.assertEqual(config["env"]["NXAK_V2_ROOT"], str(self.root))
                self.assertEqual(config["env"]["NXAK_V2_ENTRY"],
                                 str(self.package / "v2" / f"workbuddy_{role}.py"))

    def test_deterministic_new_candidate_only(self):
        a = plugin.build(self.base / "one", self.files)
        b = plugin.build(self.base / "two", self.files)
        self.assertEqual(a, b)
        with self.assertRaises(FileExistsError):
            plugin.build(self.base / "one", self.files)
        with zipfile.ZipFile(self.base / "one" / (plugin.NAME + ".zip")) as z:
            self.assertEqual(set(z.namelist()), {".codebuddy-plugin/plugin.json", "mcp.json",
                                                 "ai.workbuddy/assets/icon.svg", "README.md"})

    def test_candidate_mutations_refused(self):
        plugin.build(self.base / "one", self.files)
        folder = self.base / "one" / plugin.NAME
        (folder / "mcp.json").write_bytes(b"{}")
        with self.assertRaises(ValueError):
            plugin.verify(folder, self.files)
        (folder / "mcp.json").write_bytes(self.files["mcp.json"])
        (folder / "additional.py").touch()
        with self.assertRaises(ValueError):
            plugin.verify(folder, self.files)

    def test_version_and_installation_required(self):
        with self.assertRaises(ValueError):
            plugin.render(self.package, self.root, "1.0.0")
        with self.assertRaises(ValueError):
            plugin.render(self.package, self.base, plugin.VERSIONS[0])

    def test_engine_digest_and_marker_required(self):
        python = plugin.wb.executable(self.package)
        python.parent.mkdir(parents=True)
        python.touch()
        marker = self.package / "v2/.venv/.nxak-managed-v2"
        archive = self.base / "other.zip"
        archive.write_bytes(b"untrusted")
        for content in (b"other", b"NXAK2"):
            marker.write_bytes(content)
            with self.assertRaises(ValueError):
                plugin.checked_sources(self.package, archive)


if __name__ == "__main__":
    unittest.main()
