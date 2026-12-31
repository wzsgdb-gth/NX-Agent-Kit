"""Transactional approval, tampering and rollback tests."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
import json
from pathlib import Path
import shutil
import sqlite3
import sys
import tempfile
import unittest
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import skill_store as store
import snapshot_store


class Store(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.candidate = self.root / "candidate"
        shutil.copytree(HERE / "sample-flange", self.candidate)
        self.name = "flange-review"
        self.v1 = store.stage(self.root, self.candidate)
        store.enable(self.root, self.name, self.v1)
        self.first = store.fetch(self.root, self.name, self.v1)
        self.path = self.root / "skills.sqlite3"
        (self.candidate / "SKILL.md").write_bytes(b"Second reviewed text")
        info = self.candidate / "skill.json"
        info.write_text(json.dumps(dict(json.loads(info.read_bytes()), version="1.1.0")), encoding="utf8")
        self.v2 = store.stage(self.root, self.candidate)

    def alter(self, digest):
        with closing(sqlite3.connect(self.path)) as db:
            db.execute("UPDATE snapshots SET body=? WHERE digest=?", (b"Unreviewed", digest))
            db.commit()

    def test_corrupt_upgrade(self):
        self.alter(self.v2)
        with self.assertRaises(ValueError):
            store.enable(self.root, self.name, self.v2)
        self.assertEqual(store.fetch(self.root, self.name, self.v1), self.first)

    def test_corrupt_active_and_rollback(self):
        store.enable(self.root, self.name, self.v2)
        self.alter(self.v2)
        with self.assertRaises(ValueError):
            store.fetch(self.root, self.name, self.v2)
        with self.assertRaises(ValueError):
            store.catalog(self.root)
        store.rollback(self.root, self.name)
        self.assertEqual(store.fetch(self.root, self.name, self.v1), self.first)

    def test_failed_commit_preserves_route(self):
        with patch.object(snapshot_store, "_event", side_effect=sqlite3.OperationalError()):
            with self.assertRaises(ValueError):
                store.enable(self.root, self.name, self.v2)
        self.assertEqual(store.catalog(self.root)[0]["digest"], self.v1)

    def test_nonfile_sidecar_rejected(self):
        self.path.with_name(self.path.name + "-journal").mkdir()
        with self.assertRaises(ValueError):
            store.catalog(self.root)

    def test_concurrent_switch(self):
        def switch():
            for _ in range(10):
                store.enable(self.root, self.name, self.v2)
                store.rollback(self.root, self.name)

        def read():
            for _ in range(30):
                items = store.catalog(self.root)
                self.assertEqual(len(items), 1)
                self.assertIn((items[0]["version"], items[0]["digest"]),
                              (("1.0.0", self.v1), ("1.1.0", self.v2)))

        with ThreadPoolExecutor(max_workers=3) as pool:
            futures = [pool.submit(action) for action in (switch, read, read)]
            for future in futures:
                future.result(timeout=20)

    def test_removal_preserves_provenance(self):
        self.assertEqual(store.inspect(self.root, self.name, self.v2)["text"], "Second reviewed text")
        store.disable(self.root, self.name)
        store.remove(self.root, self.name)
        log = store.history(self.root)
        self.assertEqual(log[0]["action"], "remove")
        self.assertEqual(log[-1]["meta"]["license"], "MIT")
        self.assertEqual(log[-1]["digest"], self.v1)
        with self.assertRaises(ValueError):
            store.inspect(self.root, self.name, self.v1)
        self.assertTrue((self.candidate / "SKILL.md").is_file())

    def test_broken_db_closed(self):
        self.path.write_bytes(b"broken fixture")
        with self.assertRaises(ValueError):
            store.catalog(self.root)
        self.assertEqual(self.path.read_bytes(), b"broken fixture")

    def test_inventory_guards_rollback_disable_and_uninstall(self):
        page = store.inventory(self.root)
        self.assertTrue(page["untrusted"])
        self.assertEqual({r["digest"]: r["state"] for r in page["items"]},
                         {self.v1: "enabled", self.v2: "staged"})
        old = page["items"][0]["event"]
        store.enable(self.root, self.name, self.v2)
        with self.assertRaises(ValueError):
            store.enable(self.root, self.name, self.v1, if_event=old)
        for operation in (store.rollback, store.disable):
            with self.assertRaises(ValueError):
                operation(self.root, self.name, if_event=old)
        self.assertEqual(store.catalog(self.root)[0]["digest"], self.v2)
        page = store.inventory(self.root)
        self.assertEqual({r["digest"]: r["state"] for r in page["items"]},
                         {self.v1: "previous", self.v2: "enabled"})
        store.rollback(self.root, self.name, if_event=page["items"][0]["event"])
        store.disable(self.root, self.name, if_event=store.inventory(self.root)["items"][0]["event"])
        disabled = next(r for r in store.inventory(self.root)["items"] if r["state"] == "disabled")
        self.assertEqual(disabled["digest"], self.v1)
        store.remove(self.root, self.name, if_event=disabled["event"])
        self.assertEqual(store.inventory(self.root)["items"], [])
        store.stage(self.root, self.candidate)
        with self.assertRaises(ValueError):
            store.remove(self.root, self.name, if_event=disabled["event"])
        self.assertEqual(store.inventory(self.root)["items"][0]["state"], "staged")

    def test_paged_inventory_validates_snapshots(self):
        expected = {self.v1, self.v2}
        for index in range(32):
            (self.candidate / "SKILL.md").write_bytes(f"Candidate {index}".encode())
            expected.add(store.stage(self.root, self.candidate))
        first = store.inventory(self.root)
        second = store.inventory(self.root, first["next"])
        self.assertEqual(len(first["items"]), 32)
        self.assertEqual(len(second["items"]), 2)
        self.assertIsNone(second["next"])
        self.assertEqual([r["digest"] for r in first["items"] + second["items"]], sorted(expected))
        with self.assertRaises(ValueError):
            store.inventory(self.root, "invalid")
        self.alter(min(expected))
        with self.assertRaises(ValueError):
            store.inventory(self.root)
