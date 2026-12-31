"""Check target drift and the boundary between inspection and opt-in heartbeat."""
import json
from pathlib import Path
from unittest import TestCase
from unittest.mock import patch

import bridge_doctor as app


class Doctor(TestCase):
    def setUp(self):
        self.root = Path.cwd() / "NX"
        self.store = Path.cwd() / "cache"
        self.profile = "res" + "a"*24
        self.row = dict(root=str(self.root))
        self.route = dict(binding="a"*64, installation=self.row, process=dict(pid=9, started="111"),
                          build_key="b"*64)
        self.art = dict(dll="test.dll", build_id="c"*32, dll_sha256="d"*64)
        self.resolver = self.enterContext(patch.object(app.adapt_local, "resolve",
                                                      return_value=(self.route, [self.row])))
        self.inspect = self.enterContext(patch.object(app.bridge_cache, "inspect", return_value=self.art))
        self.reg = self.enterContext(patch.object(app.bridge_registrations, "snapshot", return_value=()))
        self.check = self.enterContext(patch.object(app.bridge_heartbeat, "check",
            return_value=dict(status="readonly_verified", build_verified=True)))
        self.enterContext(patch("subprocess.Popen", side_effect=AssertionError("no process")))
        self.enterContext(patch("socket.create_connection", side_effect=AssertionError("no sockets")))

    def diagnose(self, channel="readonly", live=False):
        report = app.diagnose(channel, [], self.store, "a"*64, "d"*64, heartbeat=live)
        for flag in ("automatic_load", "nx_started", "execution_authorized", "release_requested",
                     "write_requested", "license_checked"):
            self.assertIs(report[flag], False)
        self.assertNotIn(self.profile, json.dumps(report))
        if report["status"] != "no_registration" or live:
            self.assertNotIn("dll", report)
        return report

    def test_changed_grant_before_heartbeat(self):
        self.reg.return_value = (self.profile,)
        report = app.diagnose("readonly", [], self.store, "a"*64, "d"*64, heartbeat=True,
                              expected_profiles=("res" + "b"*24,))
        self.assertEqual(report["status"], "unverified")
        self.assertFalse(report["heartbeat_attempted"])
        self.check.assert_not_called()

    def test_passive(self):
        self.assertEqual(self.diagnose()["dll"], "test.dll")
        self.assertEqual(self.diagnose(live=True)["status"], "no_registration")
        self.reg.return_value = (self.profile,)
        self.assertEqual(self.diagnose()["status"], "registered")
        self.check.assert_not_called()

    def test_ambiguous_or_malformed(self):
        self.reg.return_value = (self.profile, "second")
        self.assertEqual(self.diagnose(live=True)["status"], "unverified")
        self.reg.side_effect = ValueError(self.profile)
        self.assertEqual(self.diagnose()["status"], "unverified")
        self.check.assert_not_called()

    def test_exact_readonly_and_preview(self):
        self.reg.return_value = (self.profile,)
        self.assertTrue(self.diagnose(live=True)["build_verified"])
        self.check.assert_called_once_with(self.root, 9, self.profile, "readonly", "c"*32)
        self.art["build_id"] = None
        self.check.return_value = dict(status="preview_verified", build_verified=True)
        self.assertTrue(self.diagnose("preview", True)["build_verified"])
        self.check.assert_called_with(self.root, 9, self.profile, "preview", "b"*64)
        self.check.return_value = dict(status="preview_compatible", build_verified=False)
        self.assertEqual(self.diagnose("preview", True)["status"], "unverified")

    def test_drift_never_reports_success(self):
        self.reg.return_value = (self.profile,)
        for mock, after in ((self.reg, ()), (self.inspect, dict(self.art, dll="changed")),
                            (self.resolver, (dict(self.route, process=dict(pid=9, started="112")), [self.row]))):
            with self.subTest(drift=after):
                mock.side_effect = [mock.return_value, after]
                self.assertEqual(self.diagnose(live=True)["status"], "unverified")
                mock.side_effect = None

    def test_stale_binding_and_bad_cache_never_connect(self):
        self.route["binding"] = "0"*64
        self.assertEqual(self.diagnose(live=True)["status"], "unverified")
        self.inspect.assert_not_called()
        self.route["binding"] = "a"*64
        self.inspect.side_effect = ValueError()
        self.assertEqual(self.diagnose(live=True)["status"], "unverified")
        self.check.assert_not_called()

    def test_expiry_or_status_failure(self):
        self.reg.return_value = (self.profile,)
        self.check.side_effect = ValueError(self.profile)
        result = self.diagnose(live=True)
        self.assertTrue(result["heartbeat_attempted"])
        self.assertFalse(result["build_verified"])
        self.check.assert_called_once()
