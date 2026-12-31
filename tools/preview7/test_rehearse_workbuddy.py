import contextlib
import io
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import rehearse_workbuddy as wb


class WorkBuddyRehearsal(unittest.TestCase):
    def setUp(self):
        self.base = Path(self.enterContext(TemporaryDirectory())).resolve()
        self.cfg = self.base / "mcp.json"
        self.nx = self.base / "NX"
        self.nx.mkdir()
        self.py = self.base / "python.exe"
        self.py.touch()
        (self.base / "v2").mkdir()
        for name in wb.TARGETS.values():
            (self.base / "v2" / name).touch()
        self.obj = {"unrelated": [1, False, "PRIVATE"], "mcpServers": {
            "nx1872": {"command": "PRIVATE", "env": {"arbitrary": "PRIVATE"}},
            "other": {"url": "PRIVATE"},
        }}
        servers = self.obj["mcpServers"]
        for name, script in (("nx_runtime", "agent.py"), ("nx_api", "src/api_service.py")):
            args = ["-B", str(self.base / script)]
            if name == "nx_runtime":
                args.append("serve")
            servers[name] = dict(command=str(self.py), args=args,
                                 env={"UGII_BASE_DIR": str(self.nx), "legacy": "PRIVATE"},
                                 metadata={"color": "purple"}, disabled=False)
        self.original = ("\ufeff" + json.dumps(self.obj, indent=3) + "\r\n").encode()
        self.cfg.write_bytes(self.original)

    def run_copy(self):
        return wb.rehearse(self.cfg, self.base, self.py, self.nx)

    def test_reversible_and_private(self):
        report = self.run_copy()
        self.assertTrue(report["rollback_byte_exact"])
        self.assertFalse(report["cutover_allowed"])
        self.assertNotIn("PRIVATE", json.dumps(report))
        self.assertNotIn(str(self.base), str(report))
        self.assertEqual(self.cfg.read_bytes(), self.original)

    def test_only_two_commands(self):
        changed = wb.candidate(self.obj, self.base, self.py, self.nx)
        self.assertEqual(changed["unrelated"], self.obj["unrelated"])
        for key, old in self.obj["mcpServers"].items():
            new = changed["mcpServers"][key]
            if key not in wb.TARGETS:
                self.assertEqual(new, old)
                continue
            self.assertEqual(new["metadata"], old["metadata"])
            self.assertEqual(new["env"], {})
            self.assertEqual(old["env"]["legacy"], "PRIVATE")
            args = ["-I", "-B", str(self.base / "v2" / wb.TARGETS[key]), "--root", str(self.nx)]
            self.assertEqual(new["args"], args + (["--background", "--gui"] if key == "nx_runtime" else []))

    def test_wrong_role_or_disabled(self):
        for change in ({"disabled": True}, {"args": ["-B", "other.py"]},
                       {"env": {"UGII_BASE_DIR": str(self.base)}}, {"url": "PRIVATE"}):
            obj = wb.decode(self.original)
            obj["mcpServers"]["nx_api"].update(change)
            with self.assertRaises(ValueError):
                wb.candidate(obj, self.base, self.py, self.nx)

    def test_cli_redacts_failures(self):
        for raw in (b'{"mcpServers":{},"mcpServers":{}}', b'{"PRIVATE":NaN}', b"PRIVATE"):
            self.cfg.write_bytes(raw)
            output = io.StringIO()
            with contextlib.redirect_stdout(output), contextlib.redirect_stderr(output):
                code = wb.main(["--config", str(self.cfg), "--package", str(self.base),
                                "--root", str(self.nx), "--python", str(self.py)])
            self.assertEqual(code, 2)
            self.assertFalse(json.loads(output.getvalue())["verified"])
            self.assertNotIn("PRIVATE", output.getvalue())
            self.assertEqual(self.cfg.read_bytes(), raw)

    def test_source_drift_never_overwritten(self):
        actual = wb.candidate

        def concurrent(*args):
            self.cfg.write_bytes(b"changed outside rehearsal")
            return actual(*args)

        with patch.object(wb, "candidate", concurrent), self.assertRaises(ValueError):
            self.run_copy()
        self.assertEqual(self.cfg.read_bytes(), b"changed outside rehearsal")

    def test_failure_leaves_source_alone(self):
        with patch.object(wb.os, "replace", side_effect=OSError), self.assertRaises(OSError):
            self.run_copy()
        self.assertEqual(self.cfg.read_bytes(), self.original)


if __name__ == "__main__":
    unittest.main()
