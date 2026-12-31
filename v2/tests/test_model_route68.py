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
