# SPDX-License-Identifier: LicenseRef-NXAK-Personal-1.1
from unittest import TestCase, IsolatedAsyncioTestCase
from unittest.mock import patch
import journal_mcp776 as api
import serve


class ReviewTests(TestCase):
    def test_host_error_is_visible(self):
        with patch.object(api, "_diagnostics", return_value={"status":"syntax_error"}):
            response = api.nxak_journal_review("python", "return 3", compile_check=True)
        self.assertEqual(response["status"], "host_syntax_error")
        self.assertEqual(response["static_status"], "no_findings")
        self.assertFalse(response["execution_authorized"])

    def test_refuse_missing_isolation(self):
        with patch.object(api, "_diagnostics", return_value={"status":"rejected"}):
            response = api.nxak_journal_review("python", "x = 1", compile_check=True)
        self.assertEqual(response["status"], "compile_rejected")
        self.assertFalse(response["admission"]["isolation_verified"])

    def test_limit(self):
        with patch.object(api, "_diagnostics") as compile_api:
            response = api.nxak_journal_review("python", "a"*65537, compile_check=True)
            compile_api.assert_not_called()
        self.assertEqual(response["status"], "limit_exceeded")

    def test_static_default(self):
        with patch.object(api, "_diagnostics") as compile_api:
            response = api.nxak_journal_review("csharp", 'System.IO.File.ReadAllText("secret-test-path");')
            compile_api.assert_not_called()
        self.assertNotIn("secret-test-path", str(response))
        self.assertFalse(response["admission"]["execution_authorized"])


class ReviewMenu(IsolatedAsyncioTestCase):
    async def test_menu_and_old_journal(self):
        app = serve.create("guide", None, None)
        result = await app.call_tool("nxak_journal_review", dict(
            language="python", source="from contextvars import ContextVar", python_version="3.6"))
        self.assertIn("stdlib_newer_than_target", str(result[1]["findings"]))
        self.assertFalse(result[1]["nx_started"])


class CompileBinding(TestCase):
    def test_tool_has_no_paths_or_controls(self):
        import inspect
        from pathlib import Path
        tool = api.bind_review(Path("configured"))
        self.assertEqual(tuple(inspect.signature(tool).parameters),
                         ("language", "source", "python_version", "compile_check"))
        with self.assertRaises(TypeError):
            tool("csharp", "class Trial{}", compile_check=True, nx_root="caller")
        with patch.object(api, "_diagnostics", return_value=dict(status="compile_valid")) as check:
            answer = tool("csharp", "class Trial{}", compile_check=True)
            self.assertEqual(check.call_args.kwargs, {"csharp": True, "root": Path("configured")})
            self.assertEqual(answer["host_compile"]["status"], "compile_valid")
            self.assertFalse(answer["admission"]["execution_authorized"])

    def test_no_root_csharp_and_rejected_source(self):
        with patch.object(api.subprocess, "run") as runner:
            for source, expected in (("class Trial{}", "configured_nx_root_required"),
                                     ("unsafe class Trial{}", "source_review")):
                result = api.nxak_journal_review("csharp", source, compile_check=True)
                self.assertEqual(result["status"], "compile_rejected")
                self.assertEqual(result["host_compile"]["reason"], expected)
            runner.assert_not_called()

    def test_compiler_result_must_match_bound_build_and_digest(self):
        import json
        from types import SimpleNamespace
        expected = dict(status="compile_error", source_sha256="a", byte_count=5,
                        scope="framework64_csc_compile_only", source_executed=False,
                        execution_authorized=False, nx_started=False, retry_allowed=False,
                        worker_checks_passed=True, cleanup_verified=True, reference_build="1872.1500",
                        diagnostics=[dict(line=2, column=3, code="CS0012")])

        def decode(**changes):
            completed = SimpleNamespace(returncode=1, stdout=json.dumps(dict(expected, **changes)).encode())
            return api._decode(completed, "a", 5, "1872.1500")

        self.assertEqual(decode(), expected)
        for changes in (dict(source_sha256="b"), dict(reference_build="2612.1700"),
                        dict(worker_checks_passed=False), dict(cleanup_verified=False),
                        dict(raw_message="secret"), dict(byte_count=6), dict(nx_started=True),
                        dict(diagnostics=[dict(line=True, column=1, code="CS0000")]),
                        dict(diagnostics=[dict(line=2, column=3, code="secret")])):
            reply = decode(**changes)
            self.assertEqual(reply["status"], "rejected")
            self.assertNotIn("secret", str(reply))

    def test_python_only_fixed_reasons(self):
        import json
        from types import SimpleNamespace
        expected = dict(status="syntax_error", source_sha256="b", byte_count=5,
                        scope="cpython312_compile_only", source_executed=False, line=1, column=2,
                        execution_authorized=False, nx_started=False, retry_allowed=False,
                        worker_checks_passed=True, cleanup_verified=True, reason="expected_colon")
        completed = SimpleNamespace(returncode=1, stdout=json.dumps(expected).encode())
        self.assertEqual(api._decode(completed, "b", 5, None), expected)
        completed.stdout = json.dumps(dict(expected, reason="secret")).encode()
        with self.assertRaises(ValueError):
            api._decode(completed, "b", 5, None)
