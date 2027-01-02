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
