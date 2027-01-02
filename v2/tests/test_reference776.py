# SPDX-License-Identifier: LicenseRef-NXAK-Personal-1.1
import sqlite3
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

import catalog
import reference776


class References(TestCase):
    def setUp(self):
        self.base = Path(self.enterContext(TemporaryDirectory())).resolve()
        self.root = self.base / "DemoA"
        self.xml(self.root, "Alpha")
        self.index = catalog.Catalog(self.root, self.base / "db")

    def xml(self, root, arg):
        path = root / "NXBIN/Managed/NXOpen.xml"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(f"""<doc><members>
        <member name="M:Demo.Make({arg})">
          <summary>Build <see cref="T:Demo.Widget">widget</see></summary>
          <param name="x">dimension</param>
          <returns>new widget</returns>
          <remarks>Deprecated, replaced by Demo.Create</remarks>
        </member></members></doc>""", encoding="utf8")

    def test_stubs_without_xml(self):
        import adapt
        peer = self.base / "DemoPython"
        file = peer / "UGOPEN/pythonStubs/NXOpen/__init__.pyi"
        file.parent.mkdir(parents=True)
        file.write_text("class Demo: ...", encoding="utf8")
        self.assertTrue(adapt.has_docs(peer))
        index = catalog.Catalog(peer, self.base / "python-db")
        index.rebuild()
        self.assertEqual(index.search("Demo")["matches"][0]["kind"], "python")

    def test_metadata(self):
        self.index.rebuild()
        result = self.index.search("Demo.Make", mode="detail")
        hit, = result["matches"]
        self.assertEqual(hit["line"], 2)
        self.assertEqual(hit["signature"], "Demo.Make(Alpha)")
        self.assertEqual(hit["summary"], "Build widget")
        self.assertEqual(hit["returns"], "new widget")
        self.assertEqual(hit["params"], ["x: dimension"])
        self.assertIn("Demo.Create", hit["deprecated_notice"])
        self.assertFalse(result["execution_verified"])
        self.assertFalse(result["truncated"])
        with self.assertRaises(ValueError):
            self.index.search("Demo", kind="../tmp")

    def test_extension_filter_and_numeric_error(self):
        with patch("uf_index776.iter_records", return_value=[
            dict(kind="error", code=720, name="UF_ERR_SAMPLE",
                 source="UGOPEN/uf_error.h", signature="UF_ERR_SAMPLE = 720", line=1)
        ]):
            self.index.rebuild()
        self.assertEqual(self.index.search("720", kind="error")["matches"][0]["code"], 720)
        self.assertFalse(self.index.search("720", kind="python")["matches"])

    def test_selection_and_version(self):
        self.index.rebuild()
        with patch("reference776.build_id", return_value="9.1"):
            with self.assertRaisesRegex(ValueError, "installation changed"):
                self.index.search("Make")
        with patch("reference776.build_id", side_effect=["A", "B"]):
            with self.assertRaisesRegex(ValueError, "build changed"):
                self.index.rebuild()
        self.assertEqual(len(self.index.search("Make")["matches"]), 1)

    def test_retired_is_not_a_declaration(self):
        folder = self.root / "UGOPEN"
        folder.mkdir()
        (folder / "uf_demo.h").write_text(
            '/* UF_DEMO_old function is now obsoleted in NX101. '
            '"NXOpen.Demo.Tool" classes have been introduced. */', encoding="ascii")
        self.index.rebuild()
        row, = self.index.search("UF_DEMO_old", kind="obsolete")["matches"]
        self.assertEqual(row["retired_in"], "NX101")
        self.assertEqual(row["alternatives"], ["NXOpen.Demo.Tool"])
        self.assertEqual(self.index.search("UF_DEMO_old", kind="ufun")["matches"], [])

    def test_same_signature_with_new_replacement_notice(self):
        self.index.rebuild()
        peer = self.base / "DemoB"
        self.xml(peer, "Alpha")
        path = peer / "NXBIN/Managed/NXOpen.xml"
        source = path.read_text(encoding="utf8")
        path.write_text(source.replace("Deprecated, replaced by Demo.Create",
                        "x" * 720 + '<para>Deprecated in NX99. Use '
                        '<see cref="M:Demo.Build(System.Double)"/> instead.</para>'
                        '<para>Use <see cref="T:Demo.Unrelated"/> for comparison.</para>'),
                        encoding="utf8")
        with patch("adapt.select_build", return_value=peer):
            report = reference776.compare(self.index, "Demo.Make", "20")
        self.assertEqual(report["common_count"], 1)
        self.assertEqual(report["peer_only"], [])
        self.assertEqual(report["peer_notices"][0]["alternatives"], ["M:Demo.Build(System.Double)"])
        self.assertIn("NX99", report["peer_notices"][0]["deprecated_notice"])
        self.assertIn("Demo.Create", report["selected_notices"][0]["deprecated_notice"])

    def test_links_are_not_implicit_migrations(self):
        raw = b"""<doc><member name="M:Demo.Old"><remarks>
          Deprecated. Do not use <see cref="M:Demo.Prohibited"/>
          Deprecated. Use <seealso cref="T:Demo.Sibling"/>
          Deprecated. Use <see cref="M:Demo.Old"/>
          Deprecated. Use <see cref="https://example.invalid/"/>
          Deprecated. Use <see cref="M:Demo.New">Demo.New</see> instead.
          Deprecated. Use <see cref="M:Demo.New">Demo.New</see> instead.
        </remarks></member></doc>"""
        row, = reference776.dotnet(raw, "test.xml")
        self.assertEqual(row["alternatives"], ["M:Demo.New"])

    def test_compare(self):
        self.index.rebuild()
        peer = self.base / "DemoB"
        self.xml(peer, "Beta")
        with patch("adapt.select_build", return_value=peer):
            report = reference776.compare(self.index, "Demo.Make", "20")
        self.assertEqual(report["selected_only"], [("dotnet-member", "Demo.Make(Alpha)")])
        self.assertEqual(report["peer_only"], [("dotnet-member", "Demo.Make(Beta)")])
        self.assertFalse(report["execution_verified"])
        self.assertEqual(len(self.index.search("Alpha")["matches"]), 1)
        with self.assertRaises(ValueError):
            reference776.compare(self.index, "Demo.Make", "../other")

    def test_outdated_alternatives_require_reindex(self):
        self.index.rebuild()
        con = sqlite3.connect(self.index.db)
        try:
            con.execute("PRAGMA user_version=0")
        finally:
            con.close()
        with self.assertRaisesRegex(ValueError, "dev_api_index"):
            self.index.search("Make")
        self.index.rebuild()
        self.assertEqual(len(self.index.search("Alpha")["matches"]), 1)

    def test_legacy_index(self):
        con = sqlite3.connect(self.index.db)
        con.close()
        with self.assertRaisesRegex(ValueError, "dev_api_index"):
            self.index.search("Make")

    def test_malformed_extension_preserves_index(self):
        self.index.rebuild()
        with patch("py_index776.iter_records", return_value=[
            dict(kind="python", name="X", source="../escape")
        ]):
            with self.assertRaises(ValueError):
                self.index.rebuild()
        self.assertEqual(len(self.index.search("Alpha")["matches"]), 1)
