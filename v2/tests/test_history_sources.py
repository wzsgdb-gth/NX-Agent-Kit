import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

import core_versions as versions
import history_sources as history
import package_v2 as pack


class HistorySources(TestCase):
    def setUp(self):
        self.home = Path(self.enterContext(TemporaryDirectory())).resolve()
        self.store = self.home / "nxak-core"

    def install(self, label, approve=True, store=None):
        store = store or self.store
        source = self.home / "source"
        (source / "v2").mkdir(exist_ok=True, parents=True)
        (source / "LICENSE").write_bytes(b"license")
        (source / "v2/old.py").write_text("raise AssertionError(%r)\n" % label, encoding="utf8")
        archive = self.home / (label + ".zip")
        with patch.object(pack, "FILES", ("LICENSE", "v2/old.py")):
            key = pack.build(archive, source)["sha256"]
            versions.install(store, archive)
        if approve:
            report = self.home / "report.json"
            report.write_text(json.dumps(dict(schema=1, package_sha256=key, offline_passed=True)))
            versions.activate(store, key, report)
        return key, store / "versions" / key

    def test_separate_stores_old_lists_and_no_mutations(self):
        versions._store(self.home, create=True)
        full = self.install("full", store=self.home)
        core = [self.install("first"), self.install("second")]
        self.install("pending", False)
        def snapshot():
            return {p: p.stat().st_mtime_ns for p in self.home.rglob("*")}
        before = snapshot()
        self.assertEqual(history.candidates(self.home), sorted(core))
        self.assertEqual(history.full_candidates(self.home), [full])
        self.assertEqual(snapshot(), before)

    def test_corrupt_records_skipped_individually(self):
        good = self.install("intact")
        key, _ = self.install("approval")
        _, tree = self.install("changed")
        _, archive = self.install("zip")
        (self.store / "approved" / key).write_bytes(b"invalid")
        (self.store / "approved" / "extra").mkdir()
        (tree / "v2/old.py").write_bytes(b"changed")
        (archive / ".package.zip").write_bytes(b"changed")
        self.assertEqual(history.candidates(self.home), [good])

    def test_invalid_store_and_empty_store(self):
        for path in (self.home, Path("relative")):
            with self.assertRaises(ValueError):
                history.candidates(path)
        self.assertFalse(self.store.exists())
        versions._store(self.store, create=True)
        self.assertEqual(history.candidates(self.home), [])
        (self.store / versions.MARKER).unlink()
        with self.assertRaises(ValueError):
            history.candidates(self.home)

    def test_sorted_limit(self):
        versions._store(self.store, create=True)
        keys = ["%064x" % i for i in range(65)]
        for key in reversed(keys):
            (self.store / "approved" / key).touch()
        with patch.object(versions, "_approved") as check:
            self.assertEqual([k for k, _ in history.candidates(self.home)], keys[:64])
            self.assertEqual(check.call_count, 64)
