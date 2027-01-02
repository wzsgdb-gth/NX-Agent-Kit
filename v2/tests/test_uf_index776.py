# SPDX-License-Identifier: LicenseRef-NXAK-Personal-1.1
"""Synthetic headers only. Never require a licensed installation in CI."""
import os
from pathlib import Path
import stat
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch

import uf_index776 as uf


class LocalUF(TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.folder = self.root / "UGOPEN"
        self.folder.mkdir()

    def write(self, filename, text):
        path = self.folder / filename
        path.write_text(text, encoding="utf-8-sig")
        return path

    def rows(self):
        return list(uf.iter_records(self.root))

    def test_c_declarations(self):
        self.write("uf_tools.h", """\
/** Construct local fixture.
 * Replaced by UF_TEST_new.
 * Environment: local
 */
extern UFUNEXPORT int UF_TEST_build(
    const char *name, /* <I> ignored, even with ) */
    int (*check)(int, int), // callback
    double out[3]
);
extern UFUN_CAMEXPORT void *UF_TEST_new(void);
extern int UF_TEST_open();
""")
        a, b, c = self.rows()
        self.assertEqual(a["signature"], "int UF_TEST_build(const char *name, int (*check)(int, int), double out[3])")
        self.assertEqual(a["params"][1], "int (*check)(int, int)")
        self.assertEqual((a["kind"], a["source"], a["line"]), ("ufun", "UGOPEN/uf_tools.h", 5))
        self.assertEqual(a["summary"], "Construct local fixture. Replaced by UF_TEST_new.")
        self.assertEqual(a["alternatives"], ["UF_TEST_new"])
        self.assertEqual((b["returns"], b["params"], b["summary"]), ("void *", [], ""))
        self.assertEqual(b["signature"], "void * UF_TEST_new(void)")
        self.assertEqual(c["signature"], "int UF_TEST_open()")

    def test_literals_comments_and_malformed_input(self):
        self.write("uf_test.h", """\
/*
extern UFUNEXPORT int UF_TEST_fake(void);
#define UF_TEST_ERROR_FAKE 92
*/
// extern int UF_TEST_skip(int x);
const char *mock = "/* archived */";
return UF_TEST_skip(1);
extern int UF_TEST_bad(int arg;
extern UFUNEXPORT int UF_TEST_good(void);
/*
extern int UF_TEST_lost(int y);
""")
        self.assertEqual([r["name"] for r in self.rows()], ["UF_TEST_good"])

    def test_error_lookup_without_evaluating_c_or_imports(self):
        self.write("uf_error_bases.h", "#define ERROR_DEMO_base 70000\n")
        self.write("uf_curve.h", """\
#include "../outside.h"
#define DEMO_BROKEN (ERROR_DEMO_base + 4) /* bad input */
#define UF_DEMO_err_alias ERROR_DEMO_base
#define UF_DEMO_ERROR_HEX 0x100e1
#define UF_DEMO_ERR_INVALID (ERROR_UNKNOWN_base + 2)
#define UF_DEMO_ERROR_OVERFLOW 999999999999999
#define UF_DEMO_ERR_RUN __import__('os').getpid()
#define UF_DEMO_ERROR_CALL(v) ((v)+7)
#define UF_RANDOM_NUMBER 361
#define UF_DEMO_ERROR_RANGE 600
""")
        (self.root / "outside.h").write_text("#define UF_TEST_ERROR_OUTSIDE 12\n")
        rows = self.rows()
        self.assertEqual([(r["name"], r["code"]) for r in rows], [
            ("DEMO_BROKEN", 70004), ("UF_DEMO_err_alias", 70000), ("UF_DEMO_ERROR_HEX", 0x100e1)])
        self.assertEqual(rows[0]["kind"], "error")
        self.assertEqual(rows[0]["line"], 2)
        self.assertIn("70004", rows[0]["signature"])

    def test_filter_and_limits(self):
        line = "extern int UF_TEST_good(void);\n"
        self.write("uf.h", line)
        self.write("uf_large.h", line * 30)
        self.write("other.h", line)
        self.write("uf_skip.py", line)
        self.write("uf_bin.h", line + "\0")
        (self.folder / "more").mkdir()
        self.write("more/uf_more.h", line)
        with patch.object(uf, "_MAX_FILE", 100):
            self.assertEqual([r["source"] for r in self.rows()], ["UGOPEN/uf.h"])
        for field in ("_MAX_ENTRIES", "_MAX_TOTAL", "_MAX_RECORDS"):
            with self.subTest(field=field), patch.object(uf, field, 1), self.assertRaises(ValueError):
                self.rows()
        self.assertFalse(list(uf.iter_records(self.root / "missing")))
        self.assertFalse(list(uf.iter_records(self.folder / "..")))

    def test_pointer_and_error_boundaries(self):
        self.write("uf_pointers.h", """\
extern const char* UF_TEST_describe(void);
#define ERROR_X_base 32000
#define ERROR_X_base 34000
#define UF_TEST_ERROR_AMBIGUOUS (ERROR_X_base + 3)
#define UF_TEST_ERROR_MISSING /* filler */
""")
        row, = self.rows()
        self.assertEqual(row["signature"], "const char* UF_TEST_describe(void)")

    def test_unsafe_headers(self):
        original = self.write("uf_real.h", "extern int UF_TEST_real(void);")
        os.link(original, self.folder / "uf_duplicate.h")
        self.assertFalse(self.rows())
        redirected = SimpleNamespace(st_mode=stat.S_IFREG, st_file_attributes=0x400)
        self.assertTrue(uf._redirected(redirected))
        self.assertTrue(uf._redirected(SimpleNamespace(st_mode=stat.S_IFLNK)))
        with patch.object(uf, "_redirected", return_value=True), patch.object(os, "scandir") as scan:
            self.assertFalse(self.rows())
            scan.assert_not_called()
