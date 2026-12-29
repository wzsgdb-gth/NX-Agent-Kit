import gc
import json
import os
import queue
import threading
import time
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import AsyncMock, patch

import manager


class ManagerTests(TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name).resolve()
        self.enterContext(patch.object(Path, "home", return_value=self.home))
        self.root = self.home / "安装" / "NX1872"
        exe = self.root / "NXBIN/ugraf.exe"
        exe.parent.mkdir(parents=True)
        exe.touch()
        self.output = self.home / "新配置.json"

    def test_diagnose(self):
        with patch.object(manager.adapt, "query") as live:
            result = manager.run("diagnose", self.root)
        live.assert_not_called()
        self.assertEqual(dict(result.rows)["目录版本线索"], "1872")
        with self.assertRaises(manager.Hint):
            manager.run("diagnose", self.home)
        with self.assertRaises(manager.Hint):
            manager.run("verify")

    def test_verify_and_save_from_worker_thread(self):
        events = queue.Queue()
        thread = threading.Thread(
            target=manager.worker,
            args=(events, "save", str(self.root), str(self.output)),
            daemon=True,
        )
        thread.start()
        action, result = events.get(timeout=60)
        self.assertEqual(action, "save")
        self.assertEqual(result.state, "完成", result.note)
        config = json.loads(self.output.read_bytes())
        self.assertEqual(set(config["mcpServers"]), {"nxak2_runtime", "nxak2_adapt"})
        with self.assertRaises(manager.Hint):
            manager.run("save", self.root, self.output)
        self.assertEqual(config, json.loads(self.output.read_bytes()))

    def test_reject_failed_verification(self):
        failed = AsyncMock(
            return_value={"ok": False, "services": {"runtime": {"status": "timeout"}}}
        )
        with patch.object(manager.doctor, "verify", failed):
            result = manager.run("save", self.root, self.output)
            self.assertEqual(result.state, "未通过")
        self.assertFalse(self.output.exists())
        config = manager.adapt.config(self.root)
        config["mcpServers"]["nxak2_background"] = {}
        with (
            patch.object(manager.adapt, "config", return_value=config),
            self.assertRaises(manager.Hint),
        ):
            manager.run("verify", self.root)

    def test_explicit_session(self):
        profile = "res" + "e" * 24
        candidates = {
            "candidates": [{"profile": profile, "pid_hint": 247, "protocol": 2}],
            "partial": False,
        }
        with (
            patch.object(manager.client, "discover", return_value=candidates),
            patch.object(
                manager.client,
                "ask",
                return_value={"result": {"connected": True, "work_part": True}},
            ) as ask,
        ):
            result = manager.run("discover", self.root)
            self.assertEqual(result.choices, (profile,))
            with self.assertRaises(manager.Hint):
                manager.run("heartbeat", self.root)
            ask.assert_not_called()
            self.assertEqual(manager.run("heartbeat", self.root, profile).state, "完成")
            ask.assert_called_once_with(self.root, profile, "nx_status")

    def test_preview_cannot_submit(self):
        path = self.home / "jobs.json"
        path.write_text('[{"length":40,"width":30,"height":20}]')
        with patch.object(manager.background_batch, "submit") as submit:
            result = manager.run("preview", "", path)
            anchored = manager.run("preview", self.root, path)
            submit.assert_not_called()
        self.assertIn("24,000", result.rows[0][0])
        self.assertNotEqual(result.rows[-1], anchored.rows[-1])
        self.assertFalse((self.home / ".nxak-v2").exists())

    def test_sample_always_offline(self):
        with (
            patch.object(manager.adapt, "installed") as installed,
            patch.object(manager.background_batch, "submit") as submit,
        ):
            result = manager.run("sample", self.home / "不存在", self.output)
            installed.assert_not_called()
            submit.assert_not_called()
        self.assertEqual(len(result.rows), 5)
        for row, label in zip(
            result.rows[:4], ("孔板", "轮廓拉伸", "旋转体", "圆弧拉伸"), strict=True
        ):
            self.assertIn(label, row[0])
        self.assertIn("未绑定安装", result.note)
        self.assertEqual(
            result.rows[-1], manager.run("preview", item=manager.SAMPLE).rows[-1]
        )
        self.assertFalse(self.output.exists())

    def test_worker_errors_redacted(self):
        events = queue.Queue()
        with patch.object(manager, "run", side_effect=RuntimeError("PRIVATE")):
            manager.worker(events, "heartbeat", self.root, "foo")
        action, result = events.get_nowait()
        self.assertEqual(action, "heartbeat")
        self.assertEqual(result.state, "未通过")
        self.assertNotIn("PRIVATE", repr(result))

    def test_tk_smoke(self):
        if os.name != "nt" and not os.getenv("DISPLAY"):
            self.skipTest("no display")
        import tkinter as tk

        try:
            window = tk.Tk()
        except tk.TclError:
            if os.name == "nt":
                raise
            self.skipTest("Tk unavailable")
        # LIFO: destroy the window, then collect Tk cycles on the GUI thread
        # before the next test can trigger collection on a worker.
        self.addCleanup(gc.collect)
        self.addCleanup(window.destroy)
        window.withdraw()
        app = manager.Manager(window, auto_scan=False)

        def finish():
            deadline = time.monotonic() + 10
            while app.busy and time.monotonic() < deadline:
                window.update()
                time.sleep(0.01)
            self.assertFalse(app.busy)

        self.assertTrue(all(b.instate(["disabled"]) for b in app.setup_buttons))
        self.assertTrue(app.heartbeat.instate(["disabled"]))
        app.sample.invoke()
        finish()
        self.assertEqual(app.status.get(), "仅预览")
        self.assertIn("圆弧拉伸", app.output.get("1.0", "end"))
        with patch.object(app.dialog, "askopenfilename", return_value="") as chooser:
            app.preview()
            self.assertEqual(
                Path(chooser.call_args.kwargs["initialdir"]),
                Path(manager.__file__).resolve().parent / "examples",
            )
        app.root.set(str(self.root))
        app.start("diagnose")
        self.assertTrue(app.busy)
        self.assertEqual(str(app.roots["state"]), "disabled")
        app.start("save", str(self.output))
        finish()
        self.assertFalse(self.output.exists())
        self.assertEqual(str(app.roots["state"]), "readonly")
        self.assertEqual(app.title.get(), "环境诊断")
        self.assertIn("1872", app.output.get("1.0", "end"))
        profile = "res" + "b" * 24
        report = {
            "candidates": [{"profile": profile, "pid_hint": 42, "protocol": 2}],
            "partial": False,
        }
        with patch.object(manager.client, "discover", return_value=report):
            app.start("discover")
            finish()
        self.assertFalse(app.profile.get())
        self.assertTrue(app.heartbeat.instate(["disabled"]))
        app.sessions.current(0)
        app.choose_profile()
        self.assertTrue(app.heartbeat.instate(["!disabled"]))
        with patch.object(
            manager.client, "ask", return_value={"result": {"connected": True}}
        ):
            app.heartbeat.invoke()
            finish()
        self.assertIsNotNone(app.expiry)
        window.after_cancel(app.expiry)
        app.expire_heartbeat()
        self.assertEqual(app.status.get(), "待核对")
        with patch.object(manager.client, "ask", side_effect=OSError):
            app.heartbeat.invoke()
            finish()
        self.assertEqual(app.profile.get(), "")
        self.assertTrue(app.heartbeat.instate(["disabled"]))
        app.start("diagnose")
        app.root.set("")
        finish()
        self.assertNotIn("1872", app.output.get("1.0", "end"))
        app.profile.set("old")
        app.clear()
        self.assertEqual(app.profile.get(), "")
