import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

import core_versions as versions
import package_v2 as pack


class CandidateStore(TestCase):
    def setUp(self):
        self.home = Path(self.enterContext(TemporaryDirectory())).resolve()
        self.store = self.home / "candidate versions"
        self.enterContext(patch.object(pack, "FILES", ("LICENSE", "v2/tool.py")))
        self.zip = self.home / "one.zip"
        self.one = self.build(self.zip, "one")
        self.report = self.home / "report.json"

    def build(self, path, content):
        root = self.home / "source"
        (root / "v2").mkdir(parents=True, exist_ok=True)
        (root / "v2/tool.py").write_text(content, encoding="utf8")
        (root / "LICENSE").write_bytes(b"license")
        return pack.build(path, root)["sha256"]

    def evidence(self, key, passed=True):
        self.report.write_text(json.dumps(
            dict(schema=1, package_sha256=key, offline_passed=passed, other="ok")),
            encoding="utf-8-sig")
        return self.report

    def installed(self, key):
        return self.store / "versions" / key

    def two_versions(self):
        versions.install(self.store, self.zip)
        versions.activate(self.store, self.one, self.evidence(self.one))
        second = self.home / "two.zip"
        two = self.build(second, "two")
        installed = versions.install(self.store, second)
        self.assertEqual(installed["current"], self.one)
        return two

    def test_install_switch_and_return(self):
        two = self.two_versions()
        state = versions.activate(self.store, two, self.evidence(two))
        self.assertEqual(state, {"current": two, "previous": self.one})
        self.assertEqual(versions.activate(self.store, two, self.evidence(two)), state)
        self.assertEqual(versions.status(self.store), state)
        self.assertEqual(versions.rollback(self.store), {"current": self.one, "previous": None})
        self.assertEqual((self.installed(two) / "v2/tool.py").read_bytes(), b"two")
        self.assertEqual((self.installed(self.one) / "v2/tool.py").read_bytes(), b"one")
        with self.assertRaises(ValueError):
            versions.rollback(self.store)
        with self.assertRaises(FileExistsError):
            versions.install(self.store, self.zip)
        self.assertEqual(versions.status(self.store)["current"], self.one)

    def test_bad_zip_and_wrong_store(self):
        busy = self.home / "source"
        initial = set(busy.iterdir())
        with self.assertRaises((ValueError, OSError)):
            versions.install(busy, self.zip)
        self.assertEqual(set(busy.iterdir()), initial)
        with self.assertRaises(ValueError):
            versions.install(Path("relative"), self.zip)
        self.zip.write_bytes(b"broken")
        with self.assertRaises((OSError, ValueError, versions.zipfile.BadZipFile)):
            versions.install(self.store, self.zip)
        self.assertFalse(self.store.exists())

    def test_bad_evidence_leaves_selection_unchanged(self):
        two = self.two_versions()
        for key, passed in ((self.one, True), (two, False), (two, 1), (two, "yes")):
            with self.assertRaises(ValueError):
                versions.activate(self.store, two, self.evidence(key, passed))
        with self.assertRaises(ValueError):
            versions.activate(self.store, "../", self.evidence(two))
        self.assertEqual(versions.status(self.store)["current"], self.one)

    def test_tree_changed_before_activation(self):
        versions.install(self.store, self.zip)
        self.assertIsNone(versions.status(self.store)["current"])
        extra = self.installed(self.one) / "extra.py"
        extra.write_bytes(b"extra")
        with self.assertRaises(ValueError):
            versions.activate(self.store, self.one, self.evidence(self.one))
        extra.unlink()
        (self.installed(self.one) / pack.MANIFEST).write_bytes(b"changed")
        with self.assertRaises(ValueError):
            versions.activate(self.store, self.one, self.evidence(self.one))
        self.assertIsNone(versions.status(self.store)["current"])

    def test_damaged_active_tree_can_roll_back(self):
        two = self.two_versions()
        versions.activate(self.store, two, self.evidence(two))
        (self.installed(two) / "v2/tool.py").write_bytes(b"damaged")
        with self.assertRaises(ValueError):
            versions.status(self.store)
        self.assertEqual(versions.rollback(self.store)["current"], self.one)
        self.assertEqual(versions.status(self.store)["current"], self.one)

    def test_damaged_target_blocks_rollback(self):
        two = self.two_versions()
        versions.activate(self.store, two, self.evidence(two))
        (self.installed(self.one) / "LICENSE").unlink()
        with self.assertRaises(ValueError):
            versions.rollback(self.store)
        self.assertEqual(versions._pointer(self.store)["current"], two)

    def test_switch_interruption_and_contention(self):
        two = self.two_versions()
        with patch.object(Path, "replace", side_effect=OSError("interrupted")):
            with self.assertRaises(OSError):
                versions.activate(self.store, two, self.evidence(two))
        with versions._mutation(self.store), self.assertRaises(FileExistsError):
            versions.activate(self.store, two, self.evidence(two))
        self.assertEqual(versions.status(self.store)["current"], self.one)

    def test_cross_release_allowlist_and_active_root(self):
        versions.install(self.store, self.zip)
        with self.assertRaises(ValueError):
            versions.active_root(self.store)
        versions.activate(self.store, self.one, self.evidence(self.one))
        (self.home / "source/v2/new.py").write_bytes(b"new")
        with patch.object(pack, "FILES", ("LICENSE", "v2/new.py", "v2/tool.py")):
            zip2 = self.home / "changed.zip"
            key = self.build(zip2, "two")
            versions.install(self.store, zip2)
            versions.activate(self.store, key, self.evidence(key))
            self.assertEqual(versions.active_root(self.store), self.installed(key) / "v2")
            versions.rollback(self.store)
            self.assertEqual(versions.active_root(self.store), self.installed(self.one) / "v2")
            (self.installed(self.one) / ".package.zip").write_bytes(b"not the original")
            with self.assertRaises(ValueError):
                versions.active_root(self.store)
