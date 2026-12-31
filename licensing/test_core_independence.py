# SPDX-License-Identifier: LicenseRef-NXAK-Personal-1.1
# Copyright (c) 2026 火条猴
"""Regression tests for the standard-library core boundary."""
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import check_core_independence as audit


class Boundaries(unittest.TestCase):
    def test_legacy_and_extensions(self):
        for name in ("src/old.py", "third_party/tool.py", "resources/sample.py",
                     "tools/hot-plugins/store.py", "v2/../src/module.py", "v2/vendor.dll",
                     *audit.RETIRED):
            with self.subTest(name=name), self.assertRaises(ValueError):
                audit.check_file(name, b"")

    def test_source_change_requires_review(self):
        for name in audit.REVIEWED:
            source = (audit.ROOT / name).read_bytes().replace(b"\r\n", b"\n")
            with self.subTest(name=name):
                audit.check_file(name, source.replace(b"\n", b"\r\n"))
                with self.assertRaises(ValueError):
                    audit.check_file(name, source + b" ")

    def test_local_modules_and_system_api(self):
        names = audit.modules(["tools/preview2/plan.py", "v2/resident/session.py"])
        src = "import json\nfrom resident import session\nfrom tools.preview2 import plan\n"
        self.assertEqual(audit.check_python("v2/example.py", src, names, set()), (set(), set()))
        audit.check_python("tools/preview2/front.py", "from . import plan", names, set())
        audit.check_python("v2/solid_journal.py", "import NXOpen.UF", names, set())
        with self.assertRaises(ValueError):
            audit.check_python("v2/example.py", "import NXOpen.UF", names, set())

    def test_retired_descriptors_stay_out(self):
        for src in ("file = root / 'roller.json'", "file = 'measure' + '.json'",
                    r"file = r'tools\preview7\SORTING.JSON'"):
            with self.subTest(src=src), self.assertRaises(ValueError):
                audit.check_python("v2/example.py", src, set(), set())

    def test_import_boundaries(self):
        for src in ("import json, nx_mcp", "from nx_bootstrap import launch",
                    "def probe():\n import mcp.server as server", "import pydantic",
                    "from resident import unknown", "from . import nx_bootstrap",
                    "import importlib\nimportlib.import_module('old')", "__import__('nx_mcp')",
                    "ctypes.WinDLL('unexpected')"):
            with self.subTest(src=src), self.assertRaises(ValueError):
                audit.check_python("v2/example.py", src, {"resident.session"}, set())

    def test_optional_imports_are_explicit_and_deferred(self):
        src = "async def run():\n from optional_mcp import require_stdio"
        selected = {"v2/optional_mcp.py"}
        self.assertEqual(audit.check_python("v2/doctor.py", src, set(), selected)[1], {"optional_mcp"})
        for name, code, scope in [("v2/doctor.py", src, set()),
                                  ("v2/doctor.py", "import optional_mcp", selected),
                                  ("v2/example.py", src, selected)]:
            with self.subTest(name=name, code=code), self.assertRaises(ValueError):
                audit.check_python(name, code, set(), scope)

    def test_clean_core_and_modified_archive(self):
        sys.path.insert(0, str(audit.ROOT / "v2"))
        import core_bundle
        with TemporaryDirectory() as directory:
            path = Path(directory).resolve() / "core.zip"
            data = core_bundle.payload(audit.ROOT)
            path.write_bytes(data)
            path.with_suffix(".zip.sha256").write_bytes(core_bundle.pack.checksum(path, data))
            self.assertTrue(audit.audit(path)["archive_checked"])
            data += b"unexpected trailer"
            path.write_bytes(data)
            path.with_suffix(".zip.sha256").write_bytes(core_bundle.pack.checksum(path, data))
            with self.assertRaises(ValueError):
                audit.audit(path)


if __name__ == "__main__":
    unittest.main()
