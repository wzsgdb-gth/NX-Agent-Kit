from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

import bridge_route68 as route
from session_switch68 import SessionSwitch


class SessionSwitchTests(TestCase):
    def setUp(self):
        base = Path(self.enterContext(TemporaryDirectory())).resolve()
        self.rows, self.procs = [], []
        for pid, version in enumerate(("1872", "2612"), start=11):
            root = base / version
            exe = root / "NXBIN/ugraf.exe"
            exe.parent.mkdir(parents=True)
            exe.write_bytes(b"test")
            self.rows.append(dict(root=str(root), version=version, fingerprint=str(pid)*32))
            self.procs.append(dict(pid=pid, started="123", path=str(exe)))
        self.enterContext(patch("subprocess.Popen", side_effect=AssertionError("offline only")))
        self.enterContext(patch.object(route.model.dispatch.compat_inventory,
                                       "scan", return_value=self.rows))
        self.processes = self.enterContext(patch.object(route.session_route.target,
                                            "_processes", return_value=self.procs[:1]))
        self.state = SessionSwitch()

    def assertInvalidated(self, report):
        self.assertFalse(self.state.current(report))
        with self.assertRaises(ValueError):
            self.state.pin(report)

    def test_follow_single_version_and_invalidate_old_epoch(self):
        a = self.state.refresh([])
        self.assertEqual(a["transition"], "acquired")
        self.assertEqual(self.state.refresh([])["transition"], "unchanged")
        self.assertEqual(self.state.pin(a), dict(pid=11, started="123", fingerprint="11"*32))
        self.processes.return_value = self.procs[1:]
        b = self.state.refresh([])
        self.assertEqual(b["transition"], "switched")
        self.assertTrue(b["invalidate_references"])
        self.assertEqual(self.state.pin(b)["pid"], 12)
        self.assertInvalidated(a)
        self.processes.return_value = self.procs[:1]
        back = self.state.refresh([])
        self.assertEqual(a["binding"], back["binding"])
        self.assertInvalidated(a)
        self.assertFalse(back["execution_authorized"] or back["automatic_load"])

    def test_multiple_sessions_require_selection_each_time(self):
        self.processes.return_value = self.procs
        a = self.state.refresh([], pid=11)
        b = self.state.refresh([], fingerprint="12"*32)
        self.assertEqual(b["transition"], "switched")
        self.assertInvalidated(a)
        blocked = self.state.refresh([])
        self.assertEqual(blocked["status"], "ambiguous")
        self.assertTrue(blocked["invalidate_references"])
        self.assertInvalidated(b)
        self.assertEqual(self.state.refresh([], pid=11, fingerprint="12"*32)["status"], "unknown")

    def test_pending_holds_until_review_resolved(self):
        a = self.state.refresh([])
        self.assertTrue(self.state.current(self.state.refresh([], pending=True)))
        self.processes.return_value = self.procs[1:]
        for opts in ({}, dict(pid=12)):
            report = self.state.refresh([], pending=True, **opts)
            self.assertEqual(report["status"], "pending_review")
            self.assertNotIn("binding", report)
            self.assertInvalidated(report)
            self.assertInvalidated(a)
        self.assertEqual(self.state.pin(self.state.refresh([]))["pid"], 12)

    def test_restart_same_pid_and_changed_installation(self):
        a = self.state.refresh([])
        self.procs[0]["started"] = "124"
        b = self.state.refresh([])
        self.assertInvalidated(a)
        self.assertEqual(self.state.pin(b)["started"], "124")
        self.rows[0]["fingerprint"] = "a"*64
        self.assertEqual(self.state.refresh([])["transition"], "switched")
        self.assertInvalidated(b)

    def test_offline_or_invalid_scan_clears_pins(self):
        a = self.state.refresh([])
        self.processes.return_value = []
        self.assertEqual(self.state.refresh([])["transition"], "lost")
        self.assertInvalidated(a)
        self.processes.return_value = self.procs[:1]
        b = self.state.refresh([])
        self.processes.side_effect = OSError()
        self.assertEqual(self.state.refresh([])["status"], "invalid")
        self.assertInvalidated(b)

    def test_altered_and_cross_session_reports_rejected(self):
        a = self.state.refresh([])
        altered = deepcopy(a)
        altered["process"]["pid"] = 12
        self.assertInvalidated(altered)
        self.assertInvalidated(SessionSwitch().refresh([]))
        self.assertTrue(self.state.current(a))
        with self.assertRaises(ValueError):
            self.state.refresh([], pending=0)
        self.assertInvalidated(a)
