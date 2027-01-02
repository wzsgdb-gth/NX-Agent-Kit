# SPDX-License-Identifier: LicenseRef-NXAK-Personal-1.1
"""Offline policy tests. Only the native diagnostic reads the caller's token."""

import json
import os
from unittest import TestCase
from unittest.mock import patch

import journal_policy776 as policy


def simulated_host():
    return dict(profile_api=True, launch_api=True, job_api=True, acl_api=True,
                appcontainer=True, elevated=False, in_job=True, capability_count=0)


class JournalAdmission(TestCase):
    def setUp(self):
        self.enterContext(patch("subprocess.Popen", side_effect=AssertionError("must not launch")))

    def denied(self, result):
        self.assertIs(result["execution_authorized"], False)
        self.assertIs(result["retry_allowed"], False)
        self.assertIs(result["nx_started"], False)
        self.assertIs(result["isolation_verified"], False)

    def windows(self, **kwargs):
        self.enterContext(patch.object(policy.sys, "platform", "win32"))
        self.enterContext(patch.object(policy.os, "name", "nt"))
        return self.enterContext(patch.object(policy, "_windows_host", **kwargs))

    def test_real_host_diagnostic(self):
        result = policy.probe()
        self.denied(result)
        json.dumps(result, allow_nan=False)
        if os.name == "nt":
            self.assertIsNotNone(result["host"])
            for key in ("appcontainer", "in_job", "elevated", "profile_api", "job_api",
                        "acl_api", "launch_api"):
                self.assertIs(type(result["host"][key]), bool)
            if not result["host"]["appcontainer"]:
                self.assertIsNone(result["host"]["capability_count"])
        else:
            self.assertEqual(result["reason"], "windows_required")

    def test_no_input_assertions(self):
        for arg in ("python.exe", "py", "C#", "", " python", "PYTHON", None, {}, 1, ["csharp"]):
            with self.assertRaises(ValueError):
                policy.admit(arg)
        for name in ("source", "isolation_verified", "token", "approved", "pid", "worker"):
            with self.assertRaises(TypeError):
                policy.admit("python", **{name: True})
        with self.assertRaises(ValueError):
            policy.admit("csharp", target="shell")

    def test_caller_even_in_container_never_authorizes_child(self):
        native = self.windows(return_value=simulated_host())
        with patch.dict(os.environ, NXAK_JOURNAL_AUTHORIZED="1", NXAK_SANDBOX_VERIFIED="1"):
            for lang in ("python", "csharp"):
                for target in ("background", "foreground"):
                    result = policy.admit(lang, target)
                    self.denied(result)
                    self.assertEqual(result["status"], "denied")
                    expected = ("nx_worker_isolation_unverified" if target == "background"
                                else "interactive_session_not_isolated")
                    self.assertEqual(result["reason"], expected)
                    result["execution_authorized"] = True
        self.assertEqual(native.call_count, 4)

    def test_missing_api_and_no_stale_diagnostics(self):
        host = simulated_host()
        host["acl_api"] = False
        self.windows(side_effect=[host, OSError("sensitive path"), AttributeError("missing export")])
        result = policy.admit("python")
        self.denied(result)
        self.assertEqual(result["missing_apis"], ["acl_api"])
        self.assertEqual(result["reason"], "windows_apis_missing")
        for _ in range(2):
            result = policy.admit("python")
            self.denied(result)
            self.assertIsNone(result["host"])
            self.assertEqual(result["reason"], "host_probe_failed")
            self.assertNotIn("sensitive", json.dumps(result))

    def test_unavailable_platform(self):
        with patch.object(policy.sys, "platform", "linux"), patch.object(policy, "_windows_host") as native:
            result = policy.admit("csharp")
            self.denied(result)
            self.assertEqual(result["reason"], "windows_required")
            native.assert_not_called()

    def test_mutable_report_cannot_grant_execution(self):
        with patch.object(policy, "probe", return_value=dict(
                execution_authorized=True, isolation_verified=True, reason="fake")):
            for lang in ("python", "csharp"):
                for target in ("background", "foreground"):
                    with self.assertRaises(PermissionError):
                        policy.require_isolation(lang, target)
