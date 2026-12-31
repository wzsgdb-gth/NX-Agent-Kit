"""Offline contract checks for a machine-local WorkBuddy modeling plugin."""
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
import zipfile

sys.path.insert(0, str(Path(__file__).resolve().parent))
import workbuddy_full_plugin as plugin


class FullPlugin(unittest.TestCase):
    def setUp(self):
        self.base = Path(self.enterContext(TemporaryDirectory())).resolve()
        self.package = self.base / "本机 & V2"
        self.root = self.base / "NX $(test)"
        (self.root / "NXBIN").mkdir(parents=True)
        (self.root / "NXBIN/ugraf.exe").touch()
        v2 = self.package / "v2"
        v2.mkdir(parents=True)
        for module in ("serve", "workbuddy_runtime", "workbuddy_api", "workbuddy_edit", "workbuddy_queries"):
            (v2 / (module + ".py")).touch()
        self.files = plugin.render(self.package, self.root)
        self.servers = json.loads(self.files["mcp.json"])["mcpServers"]

    def test_upgrade_preserves_plugin_and_connector_ids(self):
        old = plugin.previous.render(self.package, self.root, "0.7.61")
        first, last = (json.loads(f[plugin.MANIFEST]) for f in (old, self.files))
        self.assertEqual(last["name"], first["name"])
        self.assertEqual(last["version"], "0.7.62")
        icon = "ai.workbuddy/assets/icon.svg"
        self.assertEqual(self.files[icon], old[icon])

        def identities(manifest):
            return {c["name"]: (c["provider"], c["id"])
                    for c in manifest["extensions"]["ai.workbuddy"]["connectors"]}

        actual = identities(last)
        self.assertEqual(set(actual), set(self.servers))
        self.assertEqual(actual, {**identities(first),
                                  "nxak2-background": (plugin.NAME, plugin.NAME + ".nxak2-background")})

    def test_fixed_stdio_commands_and_paths_as_data(self):
        self.assertEqual(set(self.servers), {"nxak2-api", "nxak2-runtime", "nxak2-background"})
        for name, entry in self.servers.items():
            self.assertEqual(entry["type"], "stdio")
            self.assertEqual(entry["command"], "powershell.exe")
            self.assertEqual(entry["cwd"], "${PLUGIN_ROOT}")
            self.assertEqual(entry["args"][:-1], ["-NoLogo", "-NoProfile", "-NonInteractive", "-Command"])
            role = name.removeprefix("nxak2-")
            module = "serve" if role == "background" else "workbuddy_" + role
            self.assertEqual(entry["env"], dict(NXAK_V2_ROOT=str(self.root),
                                                NXAK_V2_PYTHON=str(plugin.wb.executable(self.package)),
                                                NXAK_PLUGIN_VERSION="0.7.62",
                                                NXAK_V2_ENTRY=str(self.package / "v2" / (module + ".py"))))
            command = "& $env:NXAK_V2_PYTHON -I -B $env:NXAK_V2_ENTRY"
            if role == "background":
                command += " background"
            command += " --root $env:NXAK_V2_ROOT"
            if role == "runtime":
                command += " --background --gui --live --inspect --model --queries --edit"
            self.assertEqual(entry["args"][-1], command + "; exit $LASTEXITCODE")

    def test_skill_is_packaged_and_routes_to_explicit_connectors(self):
        self.assertEqual(self.files[plugin.SKILL], Path(plugin.__file__).with_name("workbuddy_full_modeling.md").read_bytes())
        text = self.files[plugin.SKILL].decode("utf8")
        for token in [*self.servers, "nx_background_submit", "nx_background_result", "nx_toolbox"]:
            self.assertIn(token, text)

    def test_reproducible_archive_and_mutations_refused(self):
        output = self.base / "one"
        sha = plugin.build(output, self.files)
        self.assertEqual(sha, plugin.build(self.base / "two", self.files))
        with zipfile.ZipFile(output / (plugin.NAME + ".zip")) as z:
            self.assertEqual({k: z.read(k) for k in z.namelist()}, self.files)
        with self.assertRaises(FileExistsError):
            plugin.build(output, self.files)
        folder = output / plugin.NAME
        (folder / plugin.SKILL).write_bytes(b"unexpected")
        with self.assertRaises(ValueError):
            plugin.verify(folder, self.files)
        with self.assertRaises(ValueError):
            plugin.build(self.base / "other", {**self.files, "../other.txt": b""})

    def test_in_use_is_only_a_cache_marker(self):
        output = self.base / "active"
        plugin.build(output, self.files)
        folder = output / plugin.NAME
        markers = folder / ".in_use"
        markers.mkdir()
        (markers / "3024").write_bytes(b"{}")
        with self.assertRaises(ValueError):
            plugin.verify(folder, self.files)
        plugin.verify(folder, self.files, installed=True)
        (markers / "unexpected.py").touch()
        with self.assertRaises(ValueError):
            plugin.verify(folder, self.files, installed=True)

    def test_no_partial_upgrade(self):
        with self.assertRaises(ValueError):
            plugin.render(self.package, self.root, "0.7.61")
        for name in ("workbuddy_queries.py", "workbuddy_edit.py", "serve.py"):
            path = self.package / "v2" / name
            path.unlink()
            with self.assertRaises((OSError, ValueError)):
                plugin.render(self.package, self.root)
            path.touch()


if __name__ == "__main__":
    unittest.main()
