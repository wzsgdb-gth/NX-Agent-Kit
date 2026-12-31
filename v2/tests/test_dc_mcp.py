"""Offline fixtures. No Siemens executable, server process, or MCP imports required."""

import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import dc_mcp as dc


class Official(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name).resolve()
        self.workspace = self.home / "work"
        self.workspace.mkdir()
        self.root = self.install("NX A")
        build = patch.object(dc, "_build", return_value="2612.1700.0.0")
        self.build = build.start()
        self.addCleanup(build.stop)

    def install(self, name):
        root = self.home / name
        (root / "NXBIN").mkdir(parents=True)
        (root / "NXBIN/ugraf.exe").write_bytes(b"MZ")
        server = root / dc.SERVER
        server.mkdir(parents=True)
        records = {
            "DcMcpServerProfiles.json": {"designcenter": {"serverName": "designcenter"}},
            "DcMcpServer.deps.json": {"runtimeTarget": {"name": ".NETCoreApp,Version=v10.0"}},
            "DcMcpServer.runtimeconfig.json": {
                "runtimeOptions": {
                    "tfm": "net10.0",
                    "framework": {"name": "Microsoft.NETCore.App", "version": "10.0.0"},
                }
            },
        }
        for file in dc.FILES:
            raw = json.dumps(records[file]).encode() if file in records else b"MZfixture"
            (server / file).write_bytes(raw)
        return root

    def enabled(self):
        return dc.config(self.root, self.workspace, enable=True)

    def test_off_by_default(self):
        self.assertEqual(dc.config(self.root), {"mcpServers": {}})
        self.assertFalse(dc.describe(self.root)["enabled"])
        with self.assertRaises(ValueError):
            dc.validate(self.root, self.workspace, self.enabled())
        with self.assertRaises(ValueError):
            dc.config(self.root, self.workspace, enable=1)

    def test_explicit_only(self):
        with patch.dict(os.environ, {"UGII_BASE_DIR": str(self.root)}):
            for bad in (None, ".", "NX A", self.root / ".." / "NX A"):
                with self.assertRaises(ValueError):
                    dc.config(bad)
            with self.assertRaises(ValueError):
                dc.config(self.root, enable=True)
            with self.assertRaises(ValueError):
                dc.config(self.root, self.root, enable=True)

    def test_isolation(self):
        other = self.install("NX B")
        with patch.dict(os.environ, {"UGII_BASE_DIR": str(other), "MCP_SERVER": "other"}):
            data = self.enabled()
        self.assertTrue(dc.validate(self.root, self.workspace, data, enable=True))
        with self.assertRaises(ValueError):
            dc.validate(other, self.workspace, data, enable=True)
        key, = data["mcpServers"]
        entry = data["mcpServers"][key]
        self.assertTrue(key.startswith("nxak_dc_" + dc.describe(self.root)["installation_id"]))
        self.assertEqual(entry["args"], [])
        self.assertEqual(entry["type"], "stdio")
        self.assertEqual(Path(entry["command"]), self.root / dc.SERVER / "DcMcpServer.exe")
        env = entry["env"]
        self.assertEqual(env["MCP_SERVER"], "designcenter")
        self.assertEqual(env["DC_TOOL_TIMEOUT"], "60")
        self.assertEqual(Path(env["UGII_BASE_DIR"]), self.root)
        self.assertEqual(Path(env["UGII_ROOT_DIR"]), self.root / "UGII")
        self.assertEqual(Path(env["DC_LOG_FILE_PATH"]), self.workspace / "logs" / key)
        self.assertEqual(list(self.workspace.iterdir()), [])

    def test_scan(self):
        statuses = dc.scan([self.root, self.home / "missing", self.install("NX B")])
        self.assertEqual([row["available"] for row in statuses], [True, False, True])
        self.assertNotEqual(statuses[0]["server_id"], statuses[2]["server_id"])
        self.assertFalse(any(row["enabled"] for row in statuses))

    def test_wrong_build(self):
        for build in (None, "1872.1500.0.0", "12.0.0.0", "26120.0.0.0"):
            self.build.return_value = build
            self.assertFalse(dc.describe(self.root)["available"])
            with self.assertRaises(ValueError):
                self.enabled()

    def test_changed_package(self):
        data = self.enabled()
        dll = self.root / dc.SERVER / "DcMcpServer.dll"
        dll.write_bytes(b"MZreplacement")
        with self.assertRaises(ValueError):
            dc.validate(self.root, self.workspace, data, enable=True)
        dll.unlink()
        self.assertFalse(dc.describe(self.root)["available"])

    def test_invalid_metadata(self):
        file = self.root / dc.SERVER / "DcMcpServerProfiles.json"
        for text in ("null", "{", '{"designcenter":{"serverName":"simcenter3d"}}',
                     '{"designcenter":{},"designcenter":{"serverName":"designcenter"}}'):
            file.write_text(text, encoding="utf8")
            with self.assertRaises(ValueError):
                self.enabled()

    def test_client_changes(self):
        for field, value in (("args", ["--extra"]), ("command", "other.exe"), ("env", {})):
            data = self.enabled()
            entry, = data["mcpServers"].values()
            entry[field] = value
            with self.assertRaises(ValueError):
                dc.validate(self.root, self.workspace, data, enable=True)
        data = self.enabled()
        data["mcpServers"]["nxak2_runtime"] = {}
        with self.assertRaises(ValueError):
            dc.validate(self.root, self.workspace, data, enable=True)

    def test_invalid_logs(self):
        (self.workspace / "logs").write_bytes(b"existing file")
        with self.assertRaises(ValueError):
            self.enabled()


if __name__ == "__main__":
    unittest.main()
