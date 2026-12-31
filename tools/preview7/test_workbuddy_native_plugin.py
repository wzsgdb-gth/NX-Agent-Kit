"""Check the native plugin without registering or launching UG."""
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import workbuddy_native_plugin as native


class NativePlugin(unittest.TestCase):
    def setUp(self):
        self.base = Path(self.enterContext(TemporaryDirectory())).resolve()
        self.package = self.base / "engine"
        self.root = self.base / "NX & UG"
        (self.root / "NXBIN").mkdir(parents=True)
        (self.root / "NXBIN/ugraf.exe").touch()
        self.home = self.base / "background-home"
        self.home.mkdir()
        python = native.wb.executable(self.package)
        python.parent.mkdir(parents=True)
        python.touch()
        for module in ("serve", "workbuddy_runtime", "workbuddy_api", "workbuddy_edit", "workbuddy_queries"):
            (self.package / "v2" / (module + ".py")).touch()

    def test_direct_background_isolated(self):
        if not str(self.home).isascii():
            self.skipTest("Engine home must be ASCII")
        config = native.direct_background(self.package, self.root)
        self.assertEqual(list(config["mcpServers"]), ["nxak762_bg"])
        item = config["mcpServers"]["nxak762_bg"]
        self.assertEqual(item["command"], str(native.wb.executable(self.package)))
        self.assertEqual(item["args"], ["-I", "-B", str(self.package / "v2/serve.py"),
                                        "background", "--root", str(self.root)])
        for key in ("HOME", "USERPROFILE", "TEMP", "TMP"):
            self.assertEqual(item["env"][key], str(self.home))
        self.home.rmdir()
        with self.assertRaises(Exception):
            native.direct_background(self.package, self.root)

    def render(self):
        with patch.object(native, "compile_launcher", return_value=b"test fixture"):
            return native.render(self.package, self.root)

    def test_relative_executable_and_fixed_roles(self):
        if not str(self.home).isascii():
            self.skipTest("Engine home must be ASCII")
        files = self.render()
        manifest = json.loads(files[native.MANIFEST])
        self.assertEqual(manifest["version"], "0.7.63")
        servers = json.loads(files["mcp.json"])["mcpServers"]
        self.assertEqual(set(servers), {"nxak2-api", "nxak2-runtime", "nxak2-background"})
        for key, item in servers.items():
            self.assertEqual(item, dict(type="stdio", args=[key.removeprefix("nxak2-")],
                                        command="./runtime/NxakLauncher.exe", env={}, cwd="${PLUGIN_ROOT}"))
        for key in ("README.md", native.full.SKILL):
            self.assertIn((self.home / ".nxak-v2/jobs").as_posix(), files[key].decode())

    def test_only_background_redirects_profile(self):
        if not str(self.home).isascii():
            self.skipTest("Engine home must be ASCII")
        code = native.source(self.package, self.root)
        self.assertEqual(code.count("case "), 3)
        self.assertIn('if (args[0] == "background")', code)
        self.assertIn('args.Length != 1', code)
        self.assertIn("output.Flush()", code)
        self.assertIn("--live --inspect --model --queries --edit", code)
        self.assertNotIn("powershell", code.lower())
        self.assertNotIn("GetEnvironmentVariable(", code)

    def test_unsupported_version_and_missing_home_fail(self):
        with self.assertRaises(ValueError):
            native.render(self.package, self.root, "0.7.62")
        self.home.rmdir()
        with self.assertRaises((ValueError, OSError)):
            native.source(self.package, self.root)

    def test_archive_and_install_cache_checks(self):
        if not str(self.home).isascii():
            self.skipTest("Engine home must be ASCII")
        files = self.render()
        dest = self.base / "out"
        native.build(dest, files)
        folder = dest / native.NAME
        (folder / ".in_use").mkdir()
        (folder / ".in_use/123").touch()
        native.verify(folder, files, installed=True)
        with self.assertRaises(ValueError):
            native.verify(folder, files)
        (folder / native.EXE).write_bytes(b"changed")
        with self.assertRaises(ValueError):
            native.verify(folder, files, installed=True)

    @unittest.skipUnless(os.name == "nt", "Windows SDK required")
    def test_compiled_launcher_refuses_unknown_role_or_extra_parameters(self):
        if not str(self.home).isascii():
            self.skipTest("Engine home must be ASCII")
        code = native.source(self.package, self.root)
        first = native.compile_launcher(code)
        self.assertEqual(first, native.compile_launcher(code))
        binary = self.base / "NxakLauncher.exe"
        binary.write_bytes(first)
        for args in ([], ["scripts"], ["api", "--root"], [str(binary)], ["api --root"]):
            result = subprocess.run([str(binary), *args], capture_output=True, timeout=5)
            self.assertEqual((result.returncode, result.stdout), (2, b""))


if __name__ == "__main__":
    unittest.main()
