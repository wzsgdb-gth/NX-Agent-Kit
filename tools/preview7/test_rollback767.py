"""No real client files or commands. Synthetic transactions only."""
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import rollback767 as r


class Rollback(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.profile = root / "profile"
        self.profile.mkdir()
        self.folder = root / "private"
        self.program = root / "python.exe"
        self.program.touch()
        self.candidate = root / "candidate.json"
        self.mcp = self.profile / "mcp.json"
        self.settings = self.profile / "settings.json"
        self.new = {k: dict(command=str(self.program), args=["-B", f"{k}.py"]) for k in r.ALIASES}
        self.candidate.write_text(r.encode(dict(mcpServers=self.new)), encoding="utf-8")
        old = {k: dict(command=str(self.program), args=["-B", "C:/NX-Agent-Kit/" + path])
               for k, path in zip(r.ALIASES, ("src/api_service.py", "agent.py"))}
        old["other"] = {"env": {"PRIVATE": "SENTINEL"}}
        self.mcp.write_bytes(b"\xef\xbb\xbf" + json.dumps({"mcpServers": old, "x": 3}, indent=3).encode()+b"\r\n")
        self.settings.write_bytes(r.encode({"enabledPlugins": {r.V1: True, r.V2: True, "a": False},
                                            "irrelevant": ["SENTINEL"]}).encode())
        self.original = self.read()

    def read(self):
        return self.mcp.read_bytes(), self.settings.read_bytes()

    def prepare(self, archive=False):
        result = r.prepare(self.profile, self.folder, self.candidate, archive)
        self.pin = result["pin"]
        self.assertNotIn(b"SENTINEL", (self.folder/r.PLAN).read_bytes())
        self.assertEqual(self.read(), self.original)

    def run_action(self, action):
        return r.transition(self.profile, self.folder, action, self.pin)

    def test_round_trip(self):
        self.prepare()
        self.assertFalse(self.run_action("status")["changed"])
        self.assertTrue(self.run_action("switch")["changed"])
        self.assertFalse(self.run_action("switch")["changed"])
        m, s = self.read()
        self.assertTrue(m.startswith(b"\xef\xbb\xbf") and m.endswith(b"\r\n"))
        self.assertEqual(json.loads(m)["mcpServers"]["nx_runtime"], self.new["nx_runtime"])
        self.assertEqual(json.loads(s)["enabledPlugins"], {r.V1: False, r.V2: True, "a": False})
        self.assertTrue(self.run_action("rollback")["changed"])
        self.assertFalse(self.run_action("rollback")["changed"])
        self.assertEqual(self.read(), self.original)

    def test_unrelated_drift(self):
        self.prepare()
        self.run_action("switch")
        for path in (self.settings, self.mcp):
            path.write_bytes(path.read_bytes().replace(b"SENTINEL", b"EXTERNAL"))
        self.run_action("rollback")
        self.assertEqual(self.read(), tuple(raw.replace(b"SENTINEL", b"EXTERNAL") for raw in self.original))

    def test_reject_owned_drift(self):
        self.prepare()
        self.run_action("switch")
        self.mcp.write_bytes(self.mcp.read_bytes().replace(b"nx_runtime.py", b"other.py"))
        current = self.read()
        with self.assertRaises(ValueError):
            self.run_action("rollback")
        self.assertEqual(self.read(), current)

    def test_bad_pin(self):
        self.prepare()
        self.pin = "bad"
        with self.assertRaises(ValueError):
            self.run_action("switch")
        self.assertEqual(self.read(), self.original)

    def test_compensate(self):
        self.prepare()
        orig = r.replace

        def inject(path, before, payload):
            if path == self.settings:
                raise OSError("fixture")
            orig(path, before, payload)
        with patch.object(r, "replace", inject), self.assertRaises(OSError):
            self.run_action("switch")
        self.assertEqual(self.read(), self.original)

    def test_archive(self):
        path = self.profile/"plugins/cache/workbuddy-plugins-local/nx-agent-kit/1.0.0"
        (path/"runtime/workspace").mkdir(parents=True)
        (path/"runtime/workspace/private.prt").write_bytes(b"ignored")
        (path/"mcp.json").write_bytes(b"{}")
        entry = dict(scope="user", version="1.0.0", installPath=str(path))
        (self.profile/"plugins/installed_plugins.json").write_bytes(r.encode({"plugins": {r.V1: [entry]}}).encode())
        self.prepare(True)
        with r.ZipFile(self.folder/r.ARCHIVE) as z:
            self.assertEqual(z.namelist(), ["mcp.json"])
        (self.folder/r.ARCHIVE).write_bytes(b"tampered")
        with self.assertRaises(ValueError):
            self.run_action("switch")
        self.assertEqual(self.read(), self.original)

    def test_changed_target_spelling(self):
        self.mcp.write_bytes(self.mcp.read_bytes().replace(b'"nx_api":', b'"NX_API": {}, "nx_api":'))
        with self.assertRaises(ValueError):
            r.prepare(self.profile, self.folder, self.candidate)
        self.assertFalse(self.folder.exists())

    def test_no_workspace_as_backup(self):
        self.folder = self.profile / "not-allowed"
        with self.assertRaises(ValueError):
            r.prepare(self.profile, self.folder, self.candidate)
        self.assertFalse(self.folder.exists())


if __name__ == "__main__":
    unittest.main()
