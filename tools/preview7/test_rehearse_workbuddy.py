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

    def test_live_is_explicit_and_runtime_only(self):
        original = wb.candidate(self.obj, self.base, self.py, self.nx)
        live = wb.candidate(self.obj, self.base, self.py, self.nx, live=True)
        original["mcpServers"]["nx_runtime"]["args"].append("--live")
        self.assertEqual(live, original)
        report = wb.rehearse(self.cfg, self.base, self.py, self.nx, live=True)
        self.assertTrue(report["live_requested"])
        self.assertFalse(report["commands_executed"])
        self.assertEqual(self.cfg.read_bytes(), self.original)

    def test_reject_non_current_interpreter_before_probe(self):
        with patch.object(wb, "probe_stdio") as probe, self.assertRaises(ValueError):
            wb.rehearse(self.cfg, self.base, self.py, self.nx, verify_stdio=True)
        probe.assert_not_called()
        self.assertEqual(self.cfg.read_bytes(), self.original)

    def test_validate_both_commands_and_drop_extra_fields(self):
        observed = wb.candidate(self.obj, self.base, Path(sys.executable), self.nx, live=True)
        observed["mcpServers"]["nx_runtime"]["cwd"] = "PRIVATE"
        commands = wb.checked_launches(observed, self.base, self.nx, True)
        self.assertEqual(set(commands), set(wb.TARGETS))
        self.assertNotIn("PRIVATE", str(commands))
        with self.assertRaises(ValueError):
            wb.checked_launches(observed, self.base, self.nx, False)
        for key in wb.TARGETS:
            for change in ({"command": str(self.py)}, {"args": ["-c", "PRIVATE"]},
                           {"args": commands[key] + ["--only", "nx_status"]},
                           {"env": {"NAME": "PRIVATE"}}):
                altered = wb.decode(json.dumps(observed).encode())
                altered["mcpServers"][key].update(change)
                with self.assertRaises(ValueError):
                    wb.checked_launches(altered, self.base, self.nx, True)

    def test_probe_after_byte_exact_rollback_and_redact_errors(self):
        seen = []

        async def failure(commands, root, folder):
            seen.append((sorted(commands), (folder / "mcp.json").read_bytes()))
            raise RuntimeError("PRIVATE")

        output = io.StringIO()
        with patch.object(wb, "probe_stdio", failure), contextlib.redirect_stdout(output):
            code = wb.main(["--config", str(self.cfg), "--package", str(self.base),
                            "--root", str(self.nx), "--live", "--verify-stdio"])
        self.assertEqual(code, 2)
        self.assertEqual(seen, [(sorted(wb.TARGETS), self.original)])
        self.assertNotIn("PRIVATE", output.getvalue())
        self.assertEqual(self.cfg.read_bytes(), self.original)

    def test_integrated_flags_only_on_runtime_and_still_no_apply(self):
        original = wb.candidate(self.obj, self.base, self.py, self.nx)
        original["mcpServers"]["nx_runtime"]["args"] += ["--live", "--inspect", "--model"]
        for live in (True, False):
            trial = wb.candidate(self.obj, self.base, self.py, self.nx, live=live, integrated=True)
            self.assertEqual(original, trial)
        with patch.object(wb, "probe_stdio") as probe:
            report = wb.rehearse(self.cfg, self.base, self.py, self.nx, integrated=True)
        probe.assert_not_called()
        self.assertTrue(report["integrated"] and report["rollback_byte_exact"])
        self.assertFalse(report["commands_executed"] or report["client_changed"])
        self.assertEqual(self.cfg.read_bytes(), self.original)

    def test_integrated_optional_selection_modules(self):
        for filename in ("workbuddy_queries.py", "workbuddy_edit.py"):
            (self.base / "v2" / filename).write_text("# optional")
        proposed = wb.candidate(self.obj, self.base, Path(sys.executable), self.nx, integrated=True)
        launches = wb.checked_launches(proposed, self.base, self.nx, False, True)
        self.assertEqual(launches["nx_runtime"][-2:], ["--queries", "--edit"])
        self.assertNotIn("--edit", launches["nx_api"])

    def test_integrated_validation_cannot_be_silently_downgraded(self):
        prepared = wb.candidate(self.obj, self.base, Path(sys.executable), self.nx, integrated=True)
        commands = wb.checked_launches(prepared, self.base, self.nx, False, True)
        self.assertEqual(commands["nx_runtime"][-3:], ["--live", "--inspect", "--model"])
        with self.assertRaises(ValueError):
            wb.checked_launches(prepared, self.base, self.nx, True)
        prepared["mcpServers"]["nx_runtime"]["args"].remove("--inspect")
        with self.assertRaises(ValueError):
            wb.checked_launches(prepared, self.base, self.nx, True, True)

    def test_integrated_guards_require_denial_and_no_ticket(self):
        class Client:
            accepted = None

            async def call_tool(self, name, args):
                from types import SimpleNamespace
                return SimpleNamespace(isError=name != self.accepted)

        client = Client()
        wb.asyncio.run(wb.verify_offline_guards(client, self.base))
        for client.accepted in ("nx_list_features", "nx_save_part", "nx_box", "nx_hole", "nx_measure_distance",
                                "nx_create_drawing_sheet", "nx_update_views", "nx_create_note", "nx_export_pdf",
                                "nx_import", "nx_export", "nx_save", "nx_set_attribute", "nx_mirror", "nx_set_face_color"):
            with self.assertRaises(ValueError):
                wb.asyncio.run(wb.verify_offline_guards(client, self.base))
        client.accepted = None
        ticket = self.base / ".nxak-v2/pending-task.json"
        ticket.parent.mkdir()
        ticket.touch()
        with self.assertRaises(ValueError):
            wb.asyncio.run(wb.verify_offline_guards(client, self.base))
        self.assertTrue(ticket.exists())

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
