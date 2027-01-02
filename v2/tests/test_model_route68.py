"""Real MCP schemas and original background submission, with a fake runner."""
import asyncio
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from threading import Lock
from unittest import TestCase
from unittest.mock import Mock, patch

import background as bg
import bridge_route68 as route
from model_route68 import register
from session_switch68 import SessionSwitch
from serve import StrictMenu


class DynamicModel(TestCase):
    def setUp(self):
        self.home = Path(self.enterContext(TemporaryDirectory())).resolve()
        self.enterContext(patch.object(Path, "home", return_value=self.home))
        self.enterContext(patch.object(bg, "sys", Mock(platform="win32", executable=sys.executable)))
        self.enterContext(patch.object(bg.subprocess, "CREATE_NO_WINDOW", 0, create=True))
        self.launch = self.enterContext(patch.object(bg.subprocess, "Popen"))
        self.rows, self.procs = [], []
        for pid, version in enumerate(("1872", "2612"), start=11):
            root = self.home / version
            exe = root / "NXBIN/ugraf.exe"
            exe.parent.mkdir(parents=True)
            exe.touch()
            exe.with_name("run_journal.exe").write_bytes(version.encode())
            self.rows.append(dict(root=str(root), version=version, fingerprint=str(pid)*32,
                                  runner_present=True))
            self.procs.append(dict(pid=pid, started="99", path=str(exe)))
        self.enterContext(patch.object(route.model.dispatch.compat_inventory, "scan",
                                       side_effect=lambda roots: [r for r in self.rows
                                           if not roots or Path(r["root"]) in roots]))
        self.enterContext(patch.object(route.session_route.target, "_processes", return_value=self.procs))
        self.sessions, self.menu = SessionSwitch(), StrictMenu("fixture")
        self.pending = False
        self.models = register(self.menu, [], self.sessions, Lock(), lambda: self.active,
                               lambda: self.pending)
        self.first = self.select(11)

    def select(self, pid):
        report = self.sessions.refresh([], pid=pid, pending=self.pending)
        self.active = (report, dict(pid=pid)) if report["status"] == "selected" else None
        self.models.select(report)
        return report

    def tool(self, name):
        return self.menu._tool_manager.get_tool("nxak_model_" + name).fn

    def test_switch_and_keep_original_status(self):
        self.assertTrue(self.first["model_ready"])
        a = asyncio.run(self.menu.call_tool("nxak_model_submit", dict(epoch=self.first["epoch"])))[1]
        second = self.select(12)
        with self.assertRaises(ValueError):
            self.tool("submit")(self.first["epoch"])
        b = self.tool("submit")(second["epoch"])
        self.assertEqual([c.args[0][4] for c in self.launch.call_args_list],
                         [r["root"] for r in self.rows])
        self.assertEqual(self.tool("status")(a["task_id"])["model_version"], "1872")
        self.assertEqual(self.tool("result")(b["task_id"])["model_version"], "2612")
        with patch("p9.inspect_job.inspect_job", return_value={"scope": "reopened_copy"}) as check:
            self.assertEqual(self.tool("inspect")(a["task_id"])["model_version"], "1872")
            check.assert_called_once_with(self.home / "1872", a["task_id"])
            self.rows[0]["fingerprint"] = "d"*64
            with self.assertRaises(ValueError):
                self.tool("inspect")(a["task_id"])
            check.assert_called_once()

    def test_section_and_survey_stay_with_original_installation(self):
        key = self.tool("submit")(self.first["epoch"])["task_id"]
        self.select(12)
        frame = dict(origin=[0,2,0],axis=[1,0,0],up=[0,0,1],offsets=[1])
        with patch("p9.inspect_job.section_job", return_value={}) as section, \
                patch("p9.inspect_job.survey_job", return_value={}) as survey:
            with self.assertRaises(ValueError):
                self.tool("inspect")(key, survey=True, section=frame)
            for params in (dict(section=frame),dict(survey=True)):
                answer = self.tool("inspect")(key, **params)
                self.assertEqual(answer["model_version"],"1872")
            section.assert_called_once_with(self.home / "1872",key,frame)
            survey.assert_called_once_with(self.home / "1872",key)
            self.rows[0]["fingerprint"] = "e"*64
            with self.assertRaises(ValueError):
                self.tool("inspect")(key, section=frame)
            section.assert_called_once()

    def test_no_runner_keeps_read_only(self):
        self.rows[1]["runner_present"] = False
        row = self.select(12)
        self.assertFalse(row["model_ready"])
        self.assertTrue(self.sessions.current(row))
        with self.assertRaises(ValueError):
            self.tool("submit")(row["epoch"])
        self.launch.assert_not_called()

    def test_shared_schema_and_unknown_task(self):
        menu = StrictMenu("original")
        bg.register(menu, None)
        orig = next(t for t in asyncio.run(menu.list_tools()) if t.name == "nx_background_submit")
        tool = next(t for t in asyncio.run(self.menu.list_tools()) if t.name == "nxak_model_submit")
        self.assertEqual(orig.inputSchema["properties"]["shape"], tool.inputSchema["properties"]["shape"])
        self.assertIn("keyed_pulley", tool.inputSchema["properties"]["shape"]["enum"])
        self.assertIn("compound", tool.inputSchema["properties"]["shape"]["enum"])
        self.assertIn("request_id", tool.inputSchema["properties"])
        for name in ("result", "inspect", "status"):
            with self.assertRaises(ValueError):
                self.tool(name)("b"*32)
        self.launch.assert_not_called()

    def test_pending_or_process_reuse(self):
        self.pending = True
        with self.assertRaises(ValueError):
            self.tool("submit")(self.first["epoch"])
        self.pending = False
        self.procs[0]["started"] = "999"
        with self.assertRaises(ValueError):
            self.tool("submit")(self.first["epoch"])
        self.launch.assert_not_called()

    def test_changed_installation(self):
        self.rows[0]["fingerprint"] = "c"*64
        with self.assertRaises(ValueError):
            self.tool("submit")(self.first["epoch"])
        self.launch.assert_not_called()

    def test_changed_runner(self):
        (self.home / "1872/NXBIN/run_journal.exe").write_bytes(b"changed")
        with self.assertRaises(ValueError):
            self.tool("submit")(self.first["epoch"])
        self.launch.assert_not_called()

    def test_duplicate_same_epoch(self):
        submit = self.tool("submit")
        a = submit(self.first["epoch"])
        b = submit(self.first["epoch"], length=40., width=30., height=20.)
        self.assertEqual(a["task_id"], b["task_id"])
        self.assertTrue(b["duplicate"])
        self.launch.assert_called_once()

    def test_uncertain_launch_never_replayed(self):
        self.launch.side_effect = OSError()
        with self.assertRaises(OSError):
            self.tool("submit")(self.first["epoch"])
        with self.assertRaisesRegex(ValueError, "do_not_replay"):
            self.tool("submit")(self.first["epoch"])
        self.launch.assert_called_once()

    def restart(self, roots=None):
        from live_agent68 import create
        self.menu = create(roots or [], models=True)
        select = self.menu._tool_manager.get_tool("nxak_live_select").fn
        return select

    def test_mcp_status_lookup_and_implicit_numeric_normalization(self):
        def call(name, args):
            return asyncio.run(self.menu.call_tool("nxak_model_" + name, args))[1]
        args = dict(epoch=self.first["epoch"], shape="sphere", params={"d": 14.})
        key = call("submit", args)["task_id"]
        select = self.restart()
        self.assertEqual(call("status", {})["tasks"][0]["task_id"], key)
        args.update(epoch=select(pid=11)["epoch"], params={"d": 14})
        self.assertTrue(call("submit", args)["duplicate"])
        args["request_id"] = "explicit-1"
        new = call("submit", args)
        self.assertEqual(call("status", dict(request_id="explicit-1"))["task_id"], new["task_id"])
        self.assertEqual(self.launch.call_count, 2)

    def test_process_change_while_waiting_for_claim(self):
        reserve = self.models.ledger.reserve
        def change(attempt):
            result = reserve(attempt)
            self.procs[0]["started"] = "10000"
            return result
        with patch.object(self.models.ledger, "reserve", side_effect=change):
            with self.assertRaisesRegex(ValueError, "do_not_replay"):
                self.tool("submit")(self.first["epoch"])
        self.launch.assert_not_called()

    def test_recover_original_without_select_or_nx(self):
        import json
        task = self.tool("submit")(self.first["epoch"], request_id="drawing-1")
        key = task["task_id"]
        folder = bg.folder(key)
        data = bg.shapes.read_json(folder / "request.json")
        (folder / "block.prt").write_bytes(b"local fixture")
        (folder / "saved.json").write_text(json.dumps({"request": data}), encoding="utf8")
        bg.write(folder, "completed", shape="box", dimensions_mm=data,
                 artifact_sha256=bg.artifact(folder, "block.prt"))
        self.procs.clear()
        self.restart()
        self.assertEqual(self.tool("status")(request_id="drawing-1")["task_id"], key)
        self.assertEqual(self.tool("status")()["tasks"][0]["task_id"], key)
        result = self.tool("result")(key)
        self.assertEqual(result["model_epoch"], self.first["epoch"])
        self.assertEqual(result["model_version"], "1872")
        self.assertEqual(result["artifact_integrity"], "matched")
        (folder / "block.prt").write_bytes(b"changed")
        with self.assertRaisesRegex(ValueError, "artifact changed"):
            self.tool("result")(key)
        self.launch.assert_called_once()

    def test_restarted_default_and_explicit_idempotency(self):
        first = self.tool("submit")(self.first["epoch"])
        select = self.restart()
        epoch = select(pid=11)["epoch"]
        self.assertNotEqual(epoch, first["model_epoch"])
        other = self.tool("submit")(epoch, length=40, width=30, height=20)
        self.assertTrue(other["duplicate"])
        self.assertEqual(other["task_id"], first["task_id"])
        second = self.tool("submit")(epoch, request_id="another-order")
        self.assertNotEqual(second["task_id"], first["task_id"])
        select = self.restart()
        epoch = select(pid=11)["epoch"]
        self.assertTrue(self.tool("submit")(epoch, request_id="another-order")["duplicate"])
        with self.assertRaisesRegex(ValueError, "conflict"):
            self.tool("submit")(epoch, request_id="another-order", height=42.)
        with self.assertRaisesRegex(ValueError, "conflict"):
            self.tool("submit")(select(pid=12)["epoch"], request_id="another-order")
        self.assertEqual(self.launch.call_count, 2)

    def test_invalid_input_does_not_claim_id(self):
        epoch = self.first["epoch"]
        for invalid in ("", "a/b", "x" * 97):
            with self.assertRaises(ValueError):
                self.tool("submit")(epoch, request_id=invalid)
        with self.assertRaises(ValueError):
            self.tool("submit")(epoch, request_id="correctable", width=-5.)
        self.assertEqual(self.tool("status")()["tasks"], [])
        self.tool("submit")(epoch, request_id="correctable")
        self.launch.assert_called_once()

    def test_failed_start_recoverable_but_not_replayable(self):
        self.launch.side_effect = OSError()
        with self.assertRaises(OSError):
            self.tool("submit")(self.first["epoch"], request_id="broken")
        select = self.restart()
        status = self.tool("status")(request_id="broken")
        self.assertEqual(status["stage"], "launch")
        self.assertEqual(status["state"], "failed")
        with self.assertRaisesRegex(ValueError, "do_not_replay"):
            self.tool("submit")(select(pid=11)["epoch"], request_id="broken")
        self.launch.assert_called_once()

    def test_callback_failure_prevents_launch_forever(self):
        with patch.object(self.models.ledger, "bind", side_effect=OSError("write failed")):
            with self.assertRaises(OSError):
                self.tool("submit")(self.first["epoch"], request_id="unbound")
        select = self.restart()
        status = self.tool("status")(request_id="unbound")
        self.assertIsNone(status["task_id"])
        self.assertEqual(status["state"], "unknown")
        self.assertFalse(status["retry_allowed"])
        with self.assertRaisesRegex(ValueError, "do_not_replay"):
            self.tool("submit")(select(pid=11)["epoch"], request_id="unbound")
        self.launch.assert_not_called()

    def test_job_bound_before_worker_and_lost_response(self):
        def launched(cmd, **kw):
            row = self.models.ledger.lookup(request_id="lost")
            self.assertEqual(row.task_id, cmd[6])
            raise RuntimeError("lost response")
        self.launch.side_effect = launched
        with self.assertRaisesRegex(RuntimeError, "lost response"):
            self.tool("submit")(self.first["epoch"], request_id="lost")
        select = self.restart()
        status = self.tool("status")(request_id="lost")
        self.assertEqual(status["task_id"], self.launch.call_args.args[0][6])
        duplicate = self.tool("submit")(select(pid=11)["epoch"], request_id="lost")
        self.assertTrue(duplicate["duplicate"])
        self.launch.assert_called_once()

    def test_mismatch_on_disk_does_not_allow_second_worker(self):
        key = self.tool("submit")(self.first["epoch"])["task_id"]
        (bg.folder(key) / "request.json").write_bytes(b'{"l":2,"w":2,"h":2}')
        select = self.restart()
        with self.assertRaisesRegex(ValueError, "changed_model_request"):
            self.tool("status")(key)
        self.assertEqual(self.tool("status")()["tasks"][0]["state"], "unknown")
        with self.assertRaisesRegex(ValueError, "changed_model_request"):
            self.tool("submit")(select(pid=11)["epoch"])
        self.launch.assert_called_once()

    def test_recovered_inspection_respects_configured_roots(self):
        key = self.tool("submit")(self.first["epoch"])["task_id"]
        self.restart([self.home / "2612"])
        self.assertEqual(self.tool("status")(key)["model_version"], "1872")
        with patch("p9.inspect_job.inspect_job") as inspect:
            with self.assertRaisesRegex(ValueError, "installation_changed"):
                self.tool("inspect")(key)
            inspect.assert_not_called()
        self.launch.assert_called_once()

    def test_corrupt_or_removed_ledger_rejects_launch(self):
        import sqlite3
        from contextlib import closing
        key = self.tool("submit")(self.first["epoch"])["task_id"]
        path = self.models.ledger.path
        with closing(sqlite3.connect(path)) as db:
            db.execute("UPDATE attempts SET version='wrong-version'")
            db.commit()
        self.restart()
        with self.assertRaisesRegex(ValueError, "changed_model_ledger"):
            self.tool("status")(key)
        path.unlink()
        select = self.restart()
        with self.assertRaisesRegex(ValueError, "do_not_replay"):
            self.tool("submit")(select(pid=11)["epoch"])
        self.launch.assert_called_once()


class ConcurrentLedger(TestCase):
    def test_binding_starts_with_writer_lock(self):
        import sqlite3
        from unittest.mock import patch
        from job_ledger69 import Attempt, Ledger
        from types import SimpleNamespace
        with TemporaryDirectory() as tmp:
            home = Path(tmp).resolve()
            target = SimpleNamespace(root=home, fingerprint="a"*64, version="test", runner="b"*64, epoch="d"*32)
            ledger = Ledger(home)
            item = Attempt.make(target, {"shape":"box"}, "shared")
            ledger.reserve(item)
            trace = []
            connect = sqlite3.connect

            def recording(*args, **kwargs):
                db = connect(*args, **kwargs)
                db.set_trace_callback(trace.append)
                return db

            with patch("job_ledger69.sqlite3.connect", recording):
                ledger.bind(item, "3"*32, "c"*64)
            self.assertLess(trace.index("BEGIN IMMEDIATE"), trace.index("PRAGMA user_version"))

    def test_two_real_processes_one_claim(self):
        import subprocess
        from job_ledger69 import Ledger
        script = """
import sys
sys.path.insert(0, sys.argv[1])
from pathlib import Path
from types import SimpleNamespace
from job_ledger69 import Attempt, Ledger
from uuid import uuid4
home = Path(sys.argv[2])
target = SimpleNamespace(root=home, fingerprint="a"*64, version="test", runner="b"*64, epoch=uuid4().hex)
ledger = Ledger(home)
item = Attempt.make(target, {"shape":"box"}, "shared")
try:
    old = ledger.reserve(item)
except ValueError as exc:
    if "do_not_replay" not in str(exc):
        raise
    print("busy")
else:
    if old:
        print("duplicate")
    else:
        ledger.bind(item, "3"*32, "c"*64)
        print("owner")
"""
        with TemporaryDirectory() as tmp:
            home = Path(tmp).resolve()
            command = [sys.executable, "-I", "-S", "-B", "-c", script,
                       str(Path(__file__).resolve().parents[1]), str(home)]
            with subprocess.Popen(command, stdout=subprocess.PIPE, text=True) as a, \
                 subprocess.Popen(command, stdout=subprocess.PIPE, text=True) as b:
                outputs = [p.communicate(timeout=25)[0].strip() for p in (a, b)]
                self.assertEqual((a.returncode, b.returncode), (0, 0))
            self.assertEqual(outputs.count("owner"), 1)
            self.assertEqual(Ledger(home).lookup(request_id="shared").task_id, "3" * 32)
            self.assertEqual(len(Ledger(home).recent()), 1)
