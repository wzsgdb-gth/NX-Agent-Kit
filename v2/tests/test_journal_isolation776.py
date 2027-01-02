# SPDX-License-Identifier: LicenseRef-NXAK-Personal-1.1
"""Offline guard tests. The opt-in self_test CLI performs real system isolation tests."""

import contextlib
import io
import json
import subprocess
import types
import unittest
from unittest.mock import Mock, patch

import journal_isolation776 as isolation


def _result():
    return {
        "private": ["denied"] * 3, "stage": ["allowed", "denied", "denied"],
        "127.0.0.1": ["timeout", "sent"], "::1": ["denied", "denied"],
    }


class JournalIsolation(unittest.TestCase):
    def test_rejects_incomplete_or_unsafe_observations(self):
        addresses = ("127.0.0.1", "::1")
        isolation._evidence(_result(), addresses)
        for key, data in _result().items():
            omitted = _result()
            del omitted[key]
            with self.assertRaises(ValueError):
                isolation._evidence(omitted, addresses)
            for index in range(len(data)):
                wrong = _result()
                wrong[key][index] = "connected" if key in addresses else "wrong"
                with self.assertRaises(ValueError):
                    isolation._evidence(wrong, addresses)

    def test_no_environment_or_user_assertions(self):
        with self.assertRaises(TypeError):
            isolation.self_test(code="pass", approved=True)
        with patch.object(isolation.sys, "platform", "linux"):
            result = isolation.self_test()
            self.assertEqual(result["status"], "failed")
            self.assertFalse(result["execution_authorized"])
        with self.assertRaises(ValueError):
            isolation._module("anything_else")

    def test_adapters_require_isolated_python(self):
        with (patch.object(isolation.sys, "platform", "win32"),
              patch.object(isolation.sys, "version_info", (3, 12)),
              patch.object(isolation.sys, "flags", types.SimpleNamespace(isolated=0)),
              patch.object(isolation, "_module") as adapters):
            self.assertEqual(isolation.self_test()["reason"], "run_with_I_S_B")
            adapters.assert_not_called()

    def test_adapter_failure_never_echoes_paths(self):
        with (patch.object(isolation.sys, "platform", "win32"),
              patch.object(isolation.sys, "version_info", (3, 12)),
              patch.object(isolation.sys, "flags", types.SimpleNamespace(
                  isolated=1, no_site=1)),
              patch.object(isolation.sys, "dont_write_bytecode", True),
              patch.object(isolation, "_module", side_effect=RuntimeError("private"))):
            result = isolation.self_test()
            self.assertNotIn("private", json.dumps(result))
            self.assertEqual(result["reason"], "adapters")
            self.assertFalse(result["execution_authorized"])

    def test_no_gate_release_on_token_or_limits_failure(self):
        for fail in ("token", "job"):
            box, job = Mock(), Mock()
            worker = box.launch.return_value
            if fail == "job":
                job.limits.side_effect = OSError("limits")
            else:
                job.limits.return_value = contextlib.nullcontext()
            with patch.object(isolation, "_verify_token", side_effect=ValueError("identity")):
                with self.assertRaises((ValueError, OSError)):
                    isolation._run_worker(box, job, "fixture", b"[]")
            worker.stdin.write.assert_not_called()
            worker.close.assert_called_once()
            box.launch.assert_called_once_with("fixture", {}, isolation._CHILD, [])

    def test_deadline_no_retry_and_bounded_response(self):
        for fail in ("timeout", "overflow", "worker_failure", "cleanup"):
            box, job = Mock(), Mock()
            worker = box.launch.return_value
            job.limits.return_value = contextlib.nullcontext()
            worker.wait.return_value = 1 if fail == "worker_failure" else 0
            if fail == "timeout":
                worker.wait.side_effect = subprocess.TimeoutExpired("probe", 12)
            if fail == "cleanup":
                worker.close.side_effect = OSError("cleanup")
            worker.stdout = io.BytesIO(b" " * 1025 + b"{}" if fail == "overflow" else b"{}")
            with patch.object(isolation, "_verify_token"):
                with self.assertRaises((subprocess.TimeoutExpired, ValueError, OSError)):
                    isolation._run_worker(box, job, "fixture", b"[]")
            worker.stdin.write.assert_called_once_with(b"G[]\n")
            worker.wait.assert_called_once_with(timeout=12)
            worker.close.assert_called_once()
            box.launch.assert_called_once()

    def test_listener_check_not_optional(self):
        import socket
        from tempfile import TemporaryDirectory
        from pathlib import Path

        with TemporaryDirectory() as directory, contextlib.ExitStack() as stack:
            base = Path(directory)
            with (patch.object(isolation, "_owner_only", side_effect=lambda box, path: path.mkdir()),
                  patch.object(socket, "socket") as create, patch.object(isolation, "_control"),
                  patch.object(isolation, "_run_worker", return_value=_result()),
                  patch.object(isolation.select, "select", return_value=([object()], [], []))):
                create.return_value.__enter__.return_value.getsockname.return_value = ("127.0.0.1", 1)
                with self.assertRaises(ValueError):
                    isolation._exercise(None, None, base, stack)
