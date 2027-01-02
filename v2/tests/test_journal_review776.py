# SPDX-License-Identifier: LicenseRef-NXAK-Personal-1.1
"""Only synthetic source text is inspected. Nothing here launches worker processes."""

import json
import sys
from unittest import TestCase
from unittest.mock import patch

import journal_review776 as static


class StaticReview(TestCase):
    def check(self, lang, text, target=None):
        result = static.review(lang, text, python_version=target)
        self.assertEqual("static_only", result["scope"])
        for field in ("execution_authorized", "execution_verified", "compiled", "nx_started"):
            self.assertIs(result[field], False)
        self.assertNotIn("PRIVATE", json.dumps(result))
        return result

    def codes(self, result):
        return {item["code"] for item in result["findings"]}

    def test_versions_and_old_namespace(self):
        src = "from contextvars import ContextVar\nv = ContextVar('PRIVATE')"
        old = self.check("python", src, "3.6.5")
        self.assertEqual("3.6", old["target_python"])
        self.assertIn("stdlib_newer_than_target", self.codes(old))
        modern = self.check("python", src, "3.7")
        self.assertEqual("no_findings", modern["status"])
        assignment = "if (val := 42): pass"
        self.assertEqual("invalid", self.check("python", assignment, "3.7")["syntax"])
        self.assertEqual("ast_parsed", self.check("python", assignment, "3.8")["syntax"])
        for target in ("3.5", "3.99"):
            self.assertEqual("unsupported_target", self.check("python", "pass", target)["status"])
        self.assertEqual("3.%s" % sys.version_info.minor, self.check("python", "pass")["target_python"])

    def test_no_import_or_execution(self):
        source = """import NXOpen as nx
import nonexistent_PRIVATE
part = nx.Session.GetSession().Parts.Work
part.Features.CreateExtrudeBuilder(None)
part.SaveAs('D:/PRIVATE')
raise RuntimeError('PRIVATE')
"""
        result = self.check("python", source)
        self.assertEqual("ast_parsed", result["syntax"])
        self.assertEqual(["GetSession", "CreateExtrudeBuilder", "SaveAs"], result["api_queries"])
        self.assertIn("nx_session_effect", self.codes(result))
        self.assertEqual(5, result["findings"][0]["line"])

    def test_aliases_and_risk_families(self):
        source = """import pathlib as p
from subprocess import run as start
import socket, ctypes, os
f = open
f('PRIVATE')
start(['PRIVATE'])
x = os.environ
a = p.Path('PRIVATE').write_text('PRIVATE')
eval('PRIVATE')
getattr(x, 'PRIVATE')()
while True:
    pass
"""
        result = self.check("python", source)
        self.assertTrue({"filesystem", "process", "system", "environment", "native", "network",
                         "dynamic_code", "reflection", "indirect_call", "unbounded_loop_hint"}
                        <= self.codes(result))
        self.assertIn(dict(code="filesystem", line=5, column=1), result["findings"])
        self.assertIn(dict(code="process", line=6, column=1), result["findings"])

    def test_no_string_or_comment_echo(self):
        src = "# os.system('PRIVATE')\nx = 'import socket'\nobj.GetSecretPRIVATE()"
        result = self.check("python", src)
        self.assertFalse(result["api_queries"])
        self.assertFalse(result["findings"])
        source = "part = 3\nPRIVATE = (\n"
        failure = self.check("python", source)
        self.assertEqual("syntax_error", failure["status"])
        self.assertEqual("invalid_syntax", failure["findings"][0]["code"])
        self.assertGreater(failure["findings"][0]["line"], 0)
        self.assertGreater(failure["findings"][0]["column"], 0)

    def test_csharp_only_lexical(self):
        source = r'''// HttpClient Process
var ignored = "File.Open PRIVATE";
var path = @"D:\PRIVATE\path";
var x = work.Features.CreateHoleBuilder(null);
/* unsafe
   DllImport */
'''
        result = self.check("csharp", source)
        self.assertEqual("csharp_lexical_hints_only", result["analysis"])
        self.assertEqual("not_checked", result["syntax"])
        self.assertEqual("no_findings", result["status"])
        self.assertEqual(["CreateHoleBuilder"], result["api_queries"])
        self.assertEqual(4, result["calls"][0]["line"])

    def test_csharp_hints_and_unsupported_strings(self):
        src = """#load "PRIVATE"
File.WriteAllText("PRIVATE", "PRIVATE");
var c = new HttpClient();
Process.Start("PRIVATE");
[DllImport("PRIVATE")]
unsafe static extern int Unknown();
"""
        result = self.check("csharp", src)
        self.assertTrue({"filesystem", "native", "process", "network", "external_reference"}
                        <= self.codes(result))
        for literal in ('$"{foo.GetPRIVATE()}"', '"""obj.GetPRIVATE()"""'):
            result = self.check("csharp", "var x = " + literal)
            self.assertTrue(result["truncated"])
            self.assertIn("csharp_uninspected_syntax", self.codes(result))

    def test_limits(self):
        for source in ("x"*65537, "\u76d8"*30000, "0+"*1000+"1", "pass\n"*4097):
            self.assertEqual("limit_exceeded", self.check("python", source)["status"])
        with patch.object(static.ast, "parse", side_effect=AssertionError("must not parse")):
            self.assertEqual("limit_exceeded", self.check("python", "x"*5000)["status"])
        result = self.check("python", "open('PRIVATE')\n"*125)
        self.assertTrue(result["truncated"])
        self.assertEqual(64, len(result["findings"]))
        self.assertEqual(80, len(result["calls"]))

    def test_invalid_inputs(self):
        for args in [("js", "1", None), ("python", [], None), ("python", "", None),
                     ("python", "\0", None), ("python", "\ud800", None),
                     ("python", "1", 3.6), ("python", "1", "PRIVATE"),
                     ("csharp", "1", "3.8")]:
            with self.assertRaises(ValueError) as ctx:
                static.review(*args[:2], python_version=args[2])
            self.assertNotIn("PRIVATE", str(ctx.exception))
