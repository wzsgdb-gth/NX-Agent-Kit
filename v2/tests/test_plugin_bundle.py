"""Offline package boundaries. Never execute the archived plugin host or its samples."""
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import core_bundle as core
import package_v2 as pack
import plugin_bundle as plugins


class PluginBundle(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch("subprocess.Popen", side_effect=AssertionError("no subprocess")))
        self.base = Path(self.enterContext(TemporaryDirectory())).resolve()
        self.store = self.base / "nxak-plugins"
        self.report = self.base / "report.json"
        self.archive = self.base / "plugins.zip"

    def test_fixed_edition_without_nx(self):
        files = set(plugins.FILES)
        self.assertLess(files, set(pack.FILES))
        self.assertEqual(len(files), len(plugins.FILES))
        self.assertTrue({"v2/plugins.py", "tools/hot-plugins/suite_host.py",
                         "tools/hot-plugins/mcp_store.py", "tools/hot-plugins/skill_store.py",
                         "LICENSE", "LICENSE-GPL-3.0", "LICENSE-PERSONAL.md", "LICENSE-SCOPE.json", "THIRD_PARTY_NOTICES.md"} <= files)
        self.assertFalse(files & {"v2/tests/test_plugin_bundle.py", "v2/model.py",
                                  "v2/agent_local.py", "v2/measure.py", "v2/core_check.py"})
        self.assertFalse(any(name.startswith(("tools/preview", "v2/p9/", "v2/resident/",
                                              "src/", "third_party/", "v2/bridge_"))
                             or name.endswith((".cs", ".dll", ".exe")) for name in files))

    def test_editions_reject_each_other(self):
        for source, other, archive in ((plugins, core, self.archive),
                                       (core, plugins, self.base / "core.zip")):
            with self.subTest(archive=archive.name):
                pack._build(archive, pack.ROOT, source.FILES)
                self.assertEqual(source.checked(archive), source.payload(pack.ROOT))
                with self.assertRaises(ValueError):
                    other.checked(archive)
                with self.assertRaises(ValueError):
                    other.install(self.store, archive)
                self.assertFalse(self.store.exists())
                with self.assertRaises(ValueError):
                    pack.verify(archive)

    def test_modified_plugin_with_recomputed_checksum(self):
        payload = {name: pack.source_bytes(pack.ROOT / name) for name in plugins.FILES}
        payload["v2/plugins.py"] = b"raise AssertionError('must never run')"
        data = pack._encode(payload, plugins.FILES)
        self.archive.write_bytes(data)
        self.archive.with_suffix(".zip.sha256").write_bytes(pack.checksum(self.archive, data))
        with self.assertRaises(ValueError):
            plugins.install(self.store, self.archive)
        self.assertFalse(self.store.exists())

    def fixture(self, *editions):
        root = self.base / "source"
        for edition in editions:
            for name in edition.FILES:
                path = root / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(b"fixture")
        self.enterContext(patch.object(pack, "ROOT", root))
        return root

    def install(self, edition, store, name):
        archive = self.base / name
        key = pack._build(archive, pack.ROOT, edition.FILES)["sha256"]
        edition.install(store, archive)
        return dict(schema=1, edition="plugins" if edition is plugins else "core",
                    package_sha256=key, offline_passed=True, files=len(edition.FILES),
                    suite=dict(status="passed", total=96, skipped=0, default_denied=True,
                               hot_switch=True, digest_pinning=True, worker_start_gate=True,
                               windows_job_verified=(plugins.os.name == "nt"),
                               windows_sandbox_verified=(plugins.os.name == "nt")))

    def activate(self, edition, store, report):
        self.report.write_text(json.dumps(report), encoding="utf8")
        return edition.activate(store, report["package_sha256"], self.report)["current"]

    def test_missing_or_failed_evidence_cannot_activate(self):
        self.fixture(plugins)
        report = self.install(plugins, self.store, "one.zip")
        for field in ("default_denied", "hot_switch", "digest_pinning", "worker_start_gate", "windows_job_verified", "windows_sandbox_verified"):
            expected = report["suite"][field]
            for value in (None, not expected, int(expected)):
                suite = report["suite"].copy()
                if value is None:
                    del suite[field]
                else:
                    suite[field] = value
                with self.subTest(field=field, value=value), self.assertRaises(ValueError):
                    self.activate(plugins, self.store, dict(report, suite=suite))
        with self.assertRaises(ValueError):
            self.activate(plugins, self.store, dict(report, edition="core"))
        with self.assertRaises(ValueError):
            self.activate(plugins, self.store, dict(report, suite=dict(report["suite"], total=64)))
        self.assertIsNone(plugins.versions.status(self.store)["current"])

    def test_detach_requires_current_key_and_preserves_installation(self):
        root = self.fixture(plugins)
        old = self.install(plugins, self.store, "old.zip")
        first = self.activate(plugins, self.store, old)
        (root / "v2/plugins.py").write_bytes(b"new")
        new = self.install(plugins, self.store, "new.zip")
        key = self.activate(plugins, self.store, new)
        with self.assertRaises(ValueError):
            plugins.detach(self.store, first)
        self.assertEqual(plugins.versions.status(self.store)["current"], key)
        host = plugins.versions.active_root(self.store) / "plugins.py"
        result = plugins.detach(self.store, key)
        self.assertEqual(result["detached"], key)
        self.assertIs(result["running_sessions_stopped"], False)
        self.assertIsNone(plugins.versions.status(self.store)["current"])
        self.assertEqual(host.read_bytes(), b"new")
        saved, = self.store.glob("detached-*.json")
        self.assertEqual(json.loads(saved.read_bytes())["current"], key)
        self.assertEqual(self.activate(plugins, self.store, new), key)
        self.assertEqual(plugins.versions.active_root(self.store), host.parent)

    def test_upgrade_and_rollback_leave_core_unchanged(self):
        root = self.fixture(core, plugins)
        separate = self.base / "nxak-core"
        original = self.install(core, separate, "core.zip")
        core_key = self.activate(core, separate, original)
        keys = []
        for version in ("one", "two"):
            (root / "v2/plugins.py").write_bytes(version.encode())
            report = self.install(plugins, self.store, version + ".zip")
            key = self.activate(plugins, self.store, report)
            self.assertEqual(key, report["package_sha256"])
            keys.append(key)
        self.assertNotEqual(*keys)
        host = plugins.versions.active_root(self.store) / "plugins.py"
        self.assertEqual(host.read_bytes(), b"two")
        host.write_bytes(b"damaged")
        with self.assertRaises(ValueError):
            plugins.versions.active_root(self.store)
        self.assertEqual(plugins.versions.rollback(self.store)["current"], keys[0])
        self.assertEqual((plugins.versions.active_root(self.store) / "plugins.py").read_bytes(), b"one")
        self.assertEqual(core.versions.status(separate)["current"], core_key)
        self.assertEqual((core.versions.active_root(separate) / "model.py").read_bytes(), b"fixture")


if __name__ == "__main__":
    unittest.main()
