"""Check code binding, transaction boundaries and independent plugin identities."""
from contextlib import closing
import json
import math
from pathlib import Path
import shutil
import sqlite3
import sys
import tempfile
import unittest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import mcp_store as store
import mcp_worker


class Program(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.folder = self.root / "candidate"
        shutil.copytree(HERE / "sample-volume", self.folder)
        self.script = self.folder / "server.py"
        self.old = store.stage(self.root, self.folder)
        self.tool = "cylinder_volume"
        store.enable(self.root, "volume", self.old)

    def invoke(self, digest):
        source = store.fetch(self.root, "volume", digest, self.tool)
        answer = mcp_worker.invoke(source, self.tool, {"diameter_mm": 10, "height_mm": 2})
        data = json.loads(answer)
        self.assertAlmostEqual(data["volume_mm3"], 50 * math.pi)
        return data.get("unit")

    def test_new_code_same_version_needs_new_approval(self):
        script = self.script.read_text(encoding="utf8")
        self.script.write_text(script.replace('{"volume_mm3": result}', '{"volume_mm3": result, "unit": "mm3"}'),
                               encoding="utf8")
        new = store.stage(self.root, self.folder)
        self.assertNotEqual(new, self.old)
        self.assertIsNone(self.invoke(self.old))
        with self.assertRaises(ValueError):
            self.invoke(new)
        store.enable(self.root, "volume", new)
        self.script.unlink()
        self.assertEqual(self.invoke(new), "mm3")
        store.rollback(self.root, "volume")
        self.assertIsNone(self.invoke(self.old))

    def test_damaged_snapshot(self):
        with closing(sqlite3.connect(self.root / "mcps.sqlite3")) as db:
            db.execute("UPDATE snapshots SET body=?", (b"print(123)",))
            db.commit()
        with self.assertRaises(ValueError):
            store.fetch(self.root, "volume", self.old, self.tool)

    def test_single_tool(self):
        with self.assertRaises(ValueError):
            store.fetch(self.root, "volume", self.old, "other")

    def test_two_entries_are_distinct(self):
        manifest = self.folder / "plugin.json"
        meta = json.loads(manifest.read_bytes())
        manifest.write_text(json.dumps(dict(meta, name="extra")), encoding="utf8")
        other = store.stage(self.root, self.folder)
        store.enable(self.root, "extra", other)
        self.assertEqual([row["name"] for row in store.catalog(self.root)], ["extra", "volume"])
        with self.assertRaises(ValueError):
            store.fetch(self.root, "extra", self.old, self.tool)
        store.disable(self.root, "extra")
        self.assertEqual([row["name"] for row in store.catalog(self.root)], ["volume"])

    def test_bad_upgrade_preserves_active_program(self):
        self.script.write_bytes(b"raise SystemExit(1)")
        broken = store.stage(self.root, self.folder)
        with self.assertRaises(ValueError):
            store.enable(self.root, "volume", broken)
        self.assertEqual(store.catalog(self.root)[0]["digest"], self.old)
        self.assertIsNone(self.invoke(self.old))
