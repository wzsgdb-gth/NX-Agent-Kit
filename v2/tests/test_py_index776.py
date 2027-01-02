# SPDX-License-Identifier: LicenseRef-NXAK-Personal-1.1
"""Synthetic SDK fixtures only; the index must work without installing NX."""
from pathlib import Path
import os
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import py_index776 as index


class PythonIndex(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve() / "NX"
        self.api = self.root / "UGOPEN/pythonStubs/NXOpen/Shapes/__init__.pyi"
        self.py = self.root / "UGOPEN/SampleNXOpenApplications/Python/sample.py"
        self.cs = self.root / "UGOPEN/NXOpenExamples/demo.cs"

    def write(self, file, text):
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text(text, encoding="utf-8-sig")

    def records(self):
        return list(index.iter_records(self.root))

    def test_declarations(self):
        self.write(self.api, '''class Tool:
    class Mode:
        @property
        def Count(self) -> int: ...
    @overload
    def Build(self, x: int) -> Shape:
        """Deprecated. Use NXOpen.Shapes.NewBuild instead."""
    @overload
    def Build(self, x: str, *, scale: float = 1) -> Shape: ...
''')
        outer, inner, prop, first, second = self.records()
        self.assertEqual("NXOpen.Shapes.Tool", outer["name"])
        self.assertEqual("NXOpen.Shapes.Tool.Mode", inner["name"])
        self.assertIn("@property", prop["signature"])
        self.assertEqual("NXOpen.Shapes.Tool.Build", first["name"])
        self.assertEqual(first["name"], second["name"])
        self.assertNotEqual(first["signature"], second["signature"])
        self.assertEqual(6, first["line"])
        self.assertEqual(["x: int"], first["params"])
        self.assertEqual("Shape", first["returns"])
        self.assertEqual(["NXOpen.Shapes.NewBuild"], first["alternatives"])
        self.assertEqual("UGOPEN/pythonStubs/NXOpen/Shapes/__init__.pyi", first["source"])
        self.assertEqual(["x: str", "scale: float"], second["params"])

    def test_enum_and_annotated_property(self):
        self.write(self.api, """class Model:
    class Units(Enum):
        Metric: int
    Selected: Units
""")
        _, _, value, field = self.records()
        self.assertEqual("NXOpen.Shapes.Model.Units.Metric: int", value["signature"])
        self.assertEqual("Units", field["returns"])
        self.assertEqual(4, field["line"])

    def test_legacy_windows_docstring_and_invalid_files(self):
        self.write(self.api, 'class Tool:\n    """See C:\\Users\\docs"""\n')
        self.write(self.api.parent / "Invalid.pyi", "def foo(")
        self.write(self.api.parent / "Normal.pyi", "def Build(): ...")
        self.write(self.api.parents[2] / "Unrelated.pyi", "def Ignore(): ...")
        names = [r["name"] for r in self.records()]
        self.assertCountEqual(["NXOpen.Shapes.Tool", "NXOpen.Shapes.Normal.Build"], names)

    def test_examples_are_not_signatures_or_code(self):
        marker = self.root / "should-not-exist"
        self.write(self.py, f'''open({str(marker)!r}, "x")
import NXOpen
# trial.Nope()
NXOpen.Widget.Build("private_argument")
''')
        self.write(self.cs, '''using NXOpen;
/* tool.Excluded(); */
var note = "tool.Excluded()"; // tool.Excluded()
view.Display();
''')
        self.write(self.py.with_name("unrelated.py"), "file.Load()")
        self.write(self.py.with_name("other.py"), "# import NXOpen\nfile.Load()")
        self.write(self.py.with_name("broken.py"), "import NXOpen\nbroken(")
        self.write(self.py.with_name("inactive.cs"), "// using NXOpen;\nwidget.Commit();")
        self.write(self.root / "user/code.py", "import NXOpen\nfoo.Delete()")
        rows = self.records()
        self.assertEqual([("Build", 4), ("Display", 4)], [(r["name"], r["line"]) for r in rows])
        self.assertTrue(all(r["kind"] == "example" and not r["signature"] for r in rows))
        self.assertNotIn("private_argument", repr(rows))
        self.assertNotIn(str(self.root), repr(rows))
        self.assertFalse(marker.exists())

    def test_unavailable_or_oversize(self):
        self.assertEqual([], self.records())
        self.write(self.api, "class Tool: ...\nclass Other: ...\n")
        self.assertEqual([], list(index.iter_records(Path("relative"))))
        with patch.object(index, "_MAX_FILE", 2):
            self.assertEqual([], self.records())
        with patch.object(index, "_MAX_TOTAL", 2):
            self.assertEqual([], self.records())
        with patch.object(index, "_MAX_RECORDS", 1):
            self.assertEqual(1, len(self.records()))

    def test_hardlink_and_redirection(self):
        self.write(self.api, "class Tool: ...\n")
        os.link(self.api, self.root.parent / "outside")
        self.assertEqual([], self.records())
        self.write(self.py, "import NXOpen\nfoo.Bypass()")
        real = Path.resolve
        def redirected(path, *args, **kwargs):
            if path == self.py or path == self.py.parent:
                return self.root.parent
            return real(path, *args, **kwargs)
        with patch.object(Path, "resolve", redirected):
            self.assertEqual([], self.records())


if __name__ == "__main__":
    unittest.main()
