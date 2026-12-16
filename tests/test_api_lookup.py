import sys
import tempfile
import unittest
from pathlib import Path
from xml.etree.ElementTree import ParseError

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from api_lookup import build, search


class LookupTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.cache = self.root / "cache"
        self.doc = self.root / "NXBIN/managed/NXOpen.xml"
        self.doc.parent.mkdir(parents=True)
        self.doc.write_text("""<doc><members>
          <member name="M:Mock.Tools.CreateX(System.String)"><param name="key">Any</param></member>
          <member name="M:Mock.Tools.CreateX(System.Int32)"/>
          </members></doc>""",encoding="utf8")

    def test_overloads(self):
        db = build(self.root,self.cache)
        rows = search(db,"createx")["matches"]
        self.assertEqual({r["signature"] for r in rows},{"System.String","System.Int32"})
        self.assertIn("key",[r["parameters"] for r in rows])
        self.assertEqual(search(db,"absent")["matches"],[])
        self.assertEqual(db,build(self.root,self.cache))

    def test_headers(self):
        with self.assertRaises(ValueError):
            build(self.root,self.cache,True)
        inc = self.root / "UGOPEN/NXOpen"
        inc.mkdir(parents=True)
        (inc/"test.hxx").write_text("class TESTEXPORT Demo {};",encoding="utf8")
        db = build(self.root,self.cache,True)
        self.assertEqual(search(db,"Demo")["matches"][0]["source"],"C++ headers")

    def test_bad_document(self):
        db = build(self.root,self.cache)
        self.doc.write_text("<doc>",encoding="utf8")
        with self.assertRaises(ParseError):
            build(self.root,self.cache)
        self.assertEqual(len(search(db,"createx")["matches"]),2)
        self.assertFalse(list(self.cache.glob("*.tmp")))


if __name__ == "__main__":
    unittest.main()
