"""Unit tests for detached background worker spawning and doctor diagnostics."""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src import background_tasks as bg
from src import local_learning as ll


class DetachedWorkerTests(unittest.TestCase):
    def test_windows_uses_detached_and_breakaway_flags(self):
        fake_proc = mock.Mock(pid=4321)
        with mock.patch.object(bg.os, "name", "nt"), \
             mock.patch.object(bg.subprocess, "Popen", return_value=fake_proc) as popen:
            with tempfile.TemporaryFile("wb") as log:
                proc, breakaway = bg._spawn_detached_worker(["python", "worker"], log)
        self.assertIs(proc, fake_proc)
        self.assertTrue(breakaway)
        _, kwargs = popen.call_args
        expected = bg.DETACHED_PROCESS | bg.CREATE_NEW_PROCESS_GROUP | bg.CREATE_BREAKAWAY_FROM_JOB
        self.assertEqual(kwargs["creationflags"], expected)
        self.assertEqual(kwargs["stdin"], subprocess.DEVNULL)
        self.assertTrue(kwargs["close_fds"])

    def test_windows_falls_back_when_job_breakaway_denied(self):
        fake_proc = mock.Mock(pid=9876)
        denied = PermissionError("access denied")
        denied.winerror = 5
        with mock.patch.object(bg.os, "name", "nt"), \
             mock.patch.object(bg.subprocess, "Popen", side_effect=[denied, fake_proc]) as popen:
            with tempfile.TemporaryFile("wb") as log:
                proc, breakaway = bg._spawn_detached_worker(["python", "worker"], log)
        self.assertIs(proc, fake_proc)
        self.assertFalse(breakaway)
        self.assertEqual(popen.call_count, 2)
        _, second_kwargs = popen.call_args_list[1]
        self.assertEqual(
            second_kwargs["creationflags"],
            bg.DETACHED_PROCESS | bg.CREATE_NEW_PROCESS_GROUP,
        )


class DoctorDiagnosticsTests(unittest.TestCase):
    def test_classify_worker_interrupted(self):
        diag = ll.classify_failure({"status": "interrupted", "error": "Worker exited"})
        self.assertEqual(diag["category"], "worker_interrupted")
        self.assertIn("model.prt", diag["suggested_fix"])

    def test_classify_license_error_without_leaking_server(self):
        raw_log = (
            "SPLM_LICENSE_SERVER=28000@secret-license-host.corp\n"
            "FlexNet Licensing error:-96,7\n"
            "NX Error 920001: Cannot connect to license server system.\n"
        )
        diag = ll.classify_failure({"status": "failed", "exit_code": 1}, nx_log=raw_log)
        self.assertEqual(diag["category"], "license_unavailable")
        self.assertIn("-96", diag["error_codes"])
        self.assertIn("920001", diag["error_codes"])
        serialized = json.dumps(diag, ensure_ascii=False)
        self.assertNotIn("secret-license-host.corp", serialized)
        self.assertNotIn("28000@", serialized)

    def test_classify_temp_dir_error(self):
        diag = ll.classify_failure(
            {"status": "failed", "exit_code": 2},
            nx_log="Failed to create temporary file in UGII_TMP_DIR: permission denied",
        )
        self.assertEqual(diag["category"], "temp_dir_error")

    def test_classify_api_mismatch(self):
        diag = ll.classify_failure(
            {"status": "failed", "exit_code": 0},
            result_data={"ok": False, "error": "AttributeError: 'FeatureCollection' object has no attribute 'CreateFoo'"},
        )
        self.assertEqual(diag["category"], "api_or_version_mismatch")
        self.assertIn("AttributeError", diag["error_codes"])

    def test_classify_geometry_failure(self):
        diag = ll.classify_failure(
            {"status": "failed", "exit_code": 0, "geometry_verified": False},
            result_data={"ok": True, "reopened_verified": False},
        )
        self.assertEqual(diag["category"], "geometry_verification_failed")

    def test_diagnose_background_jobs_scans_recent_states(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            ok_dir = root / ("a" * 32)
            ok_dir.mkdir()
            (ok_dir / "state.json").write_text(
                json.dumps({"task_id": "a" * 32, "status": "succeeded", "geometry_verified": True}),
                encoding="utf-8",
            )
            bad_dir = root / ("b" * 32)
            bad_dir.mkdir()
            (bad_dir / "state.json").write_text(
                json.dumps({"task_id": "b" * 32, "status": "running", "worker_pid": 999999}),
                encoding="utf-8",
            )
            with mock.patch.object(ll, "_pid_alive", return_value=False):
                rows = ll._diagnose_background_jobs([root])
            by_id = {r["task_id"]: r for r in rows}
            self.assertNotIn("diagnosis", by_id["a" * 32])
            self.assertEqual(by_id["b" * 32]["status"], "interrupted")
            self.assertEqual(by_id["b" * 32]["diagnosis"]["category"], "worker_interrupted")


if __name__ == "__main__":
    unittest.main()
