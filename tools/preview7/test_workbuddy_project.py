"""Exercise project staging and retirement without launching a client or an NX process."""
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import workbuddy_project as project


class WorkBuddyProject(unittest.TestCase):
    def setUp(self):
        base = Path(self.enterContext(TemporaryDirectory())).resolve()
        self.out = base / "project"
        self.package = base / "trusted"
        self.root = base / "ug"
        (self.root / "NXBIN").mkdir(parents=True)
        (self.root / "NXBIN/ugraf.exe").touch()
        python = project.executable(self.package)
        python.parent.mkdir(parents=True)
        python.touch()
        (self.package / "v2/.venv/.nxak-managed-v2").write_bytes(b"NXAK2")
        for role in project.ROLES:
            (self.package / "v2" / f"workbuddy_{role}.py").touch()
        self.config = self.out / ".workbuddy/mcp.json"

    def prepare(self):
        return project.prepare(self.package, self.root, self.out)

    def fake_receipt(self, stage, role):
        meta, _ = project.state(self.out)
        project.write(self.out / project.AUDIT / f"{stage}-{role}.json", project.receipt(meta, stage, role))

    def test_local_plugin_is_separate_and_stage_bound(self):
        import workbuddy_check_plugin as plugin
        import zipfile
        self.prepare()
        dest = self.out.parent / "nxak-v2-check.zip"
        plugin.build(self.out, dest)
        with self.assertRaises(FileExistsError):
            plugin.build(self.out, dest)
        with zipfile.ZipFile(dest) as archive:
            manifest = json.loads(archive.read(".codebuddy-plugin/plugin.json"))
            services = json.loads(archive.read("mcp.json"))["mcpServers"]
        self.assertEqual(manifest["name"], "nxak-v2-check")
        entries = manifest["extensions"]["ai.workbuddy"]["connectors"]
        self.assertEqual({c["name"] for c in entries}, set(services))
        for role in project.ROLES:
            item = services["nxak760-" + role]
            self.assertEqual(item["args"], json.loads(self.config.read_bytes())
                             ["mcpServers"]["nxak760_" + role]["args"])
            self.fake_receipt(1, role)
        project.transition(self.out, "reload")
        self.assertNotEqual(json.loads(plugin.render(self.out)["mcp.json"])["mcpServers"], services)
        project.transition(self.out, "retire")
        with self.assertRaises(ValueError):
            plugin.render(self.out)

    def test_no_overwrite_or_global_config(self):
        self.out.mkdir()
        with self.assertRaises(FileExistsError):
            self.prepare()
        self.assertFalse(self.config.exists())
        with self.assertRaises(ValueError):
            project.prepare(self.package, self.root, self.package / "other")

    def test_dedicated_tool_names_and_no_write_options(self):
        result = self.prepare()
        self.assertEqual(result["pending"], ["nxak760_api_check", "nxak760_runtime_check"])
        servers = json.loads(self.config.read_bytes())["mcpServers"]
        self.assertEqual(set(servers), {"nxak760_runtime", "nxak760_api"})
        for service in servers.values():
            self.assertEqual(service["command"], str(project.executable(self.package)))
            self.assertEqual(service["env"], {})
            self.assertEqual(service["args"][:4], ["-I", "-B", str(project.SELF), "host"])
            self.assertFalse(set(service["args"]) & {"--live", "--model", "--background", "--gui"})

    def test_reload_requires_both_receipts(self):
        self.prepare()
        first = self.config.read_bytes()
        self.fake_receipt(1, "api")
        with self.assertRaises(ValueError):
            project.transition(self.out, "reload")
        self.assertEqual(first, self.config.read_bytes())
        self.fake_receipt(1, "runtime")
        result = project.transition(self.out, "reload")
        self.assertFalse(result["client_reload_observed"])
        self.assertEqual(result["pending"], ["nxak760_api_reload", "nxak760_runtime_reload"])
        self.assertNotEqual(first, self.config.read_bytes())
        self.fake_receipt(2, "api")
        self.fake_receipt(2, "runtime")
        self.assertTrue(project.status(self.out)["client_reload_observed"])
        final = project.transition(self.out, "retire")
        self.assertTrue(final["retired"])
        self.assertFalse(final["cutover_allowed"])
        self.assertFalse(self.config.exists())

    def test_early_retirement_and_tamper_refusal(self):
        self.prepare()
        initial = self.config.read_bytes()
        self.config.write_bytes(initial + b" ")
        for action in ("reload", "retire"):
            with self.assertRaises(ValueError):
                project.transition(self.out, action)
            self.assertEqual(self.config.read_bytes(), initial + b" ")
        self.config.write_bytes(initial)
        self.assertTrue(project.transition(self.out, "retire")["retired"])
        self.assertEqual((self.out / project.AUDIT / "retired.json").read_bytes(), initial)

    def test_mismatched_receipt_rejected(self):
        self.prepare()
        project.write(self.out / project.AUDIT / "1-api.json", b"{}")
        self.fake_receipt(1, "runtime")
        self.assertEqual(project.status(self.out)["pending"], ["nxak760_api_check"])
        with self.assertRaises(ValueError):
            project.transition(self.out, "reload")


if __name__ == "__main__":
    unittest.main()
