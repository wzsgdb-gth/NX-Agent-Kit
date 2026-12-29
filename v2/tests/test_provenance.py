import json
import zipfile
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

import provenance


class Provenance(TestCase):
    def setUp(self):
        self.home = Path(self.enterContext(TemporaryDirectory()))
        self.v2 = self.home / "v2"
        self.v2.mkdir()
        self.file = self.v2 / "example.py"
        self.lines = [f"private_example_{i} = {i}" for i in range(11)]
        self.file.write_text("\n".join(self.lines), encoding="utf8")
        self.old = self.home / "third_party"
        self.old.mkdir()

    def test_scope_and_boundaries(self):
        path = self.old / "old.py"
        path.write_bytes(
            ("# comment\r\n" + "\r\n\r\n".join(self.lines)).replace(" ", "").encode()
        )
        ignored = self.home / ".venv"
        ignored.mkdir()
        (ignored / "ignore.py").write_bytes(path.read_bytes())
        result = provenance.scan(self.v2, [self.home])
        source = result["references"][0]
        self.assertEqual(source["files"], {"third_party": 1})
        self.assertEqual(source["matches"][0]["windows"], 2)
        self.assertEqual(source["matches"][0]["reference_line"], 2)
        self.assertNotIn("private_example", json.dumps(result))
        self.assertNotIn(str(self.home), json.dumps(result))
        self.assertEqual(result, provenance.scan(self.v2, [self.home]))

    def test_dependency_hints(self):
        self.file.write_text(
            "from nx_mcp import example\nimport mcp, sys\nimportlib.import_module('nxopen_mcp.parser')\n",
            encoding="utf8",
        )
        (self.v2 / "A.cs").write_text(
            "using System;\nusing NXOpen;\nusing Nxak.Resident;", encoding="utf8"
        )
        (self.old / "old.py").touch()
        report = provenance.scan(self.v2, [self.home])
        self.assertEqual(
            {i["module"] for i in report["legacy_import_hints"]},
            {"nx_mcp", "nxopen_mcp"},
        )
        self.assertEqual(
            report["external_names"], {"NXOpen": ["A.cs"], "mcp": ["example.py"]}
        )
        self.assertEqual(
            report["dynamic_and_process_calls"][0]["call"], "import_module"
        )

    def test_zip_and_folders(self):
        code = "\n".join(f"int n{i} = {i};" for i in range(10))
        (self.v2 / "A.cs").write_bytes(code.encode())
        (self.old / "B.cs").write_bytes(code.encode())
        path = self.home / "ref.zip"
        with zipfile.ZipFile(path, "w") as z:
            z.writestr("repo-name/third_party/B.cs", code.replace("\n", "\r\n"))
            z.writestr("repo-name/v2/ignore.py", self.file.read_bytes())
        folder, archive = provenance.scan(self.v2, [self.home, path])["references"]
        self.assertEqual(folder["inventory_sha256"], archive["inventory_sha256"])
        self.assertEqual(archive["matches"][0]["windows"], 1)

    def test_incomplete_and_unsafe_archive(self):
        with self.assertRaises(ValueError):
            provenance.scan(self.v2, [self.home])
        path = self.home / "ref.zip"
        with zipfile.ZipFile(path, "w") as z:
            z.writestr("../escape.py", "x=1")
        with self.assertRaises(ValueError):
            provenance.scan(self.v2, [path])

    def test_no_cross_file_match(self):
        for i, lines in enumerate((self.lines[:6], self.lines[6:])):
            (self.old / f"old{i}.py").write_text("\n".join(lines), encoding="utf8")
        self.assertEqual(
            provenance.scan(self.v2, [self.home])["references"][0]["matches"], []
        )
