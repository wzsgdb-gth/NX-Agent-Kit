"""The independent edition has its own fixed payload and activation checks."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

import core_bundle as core
import package_v2 as pack


class Bundle(TestCase):
    def setUp(self):
        self.base = Path(self.enterContext(TemporaryDirectory())).resolve()
        self.archive = self.base / "core.zip"
        self.store = self.base / "local"
        self.report = self.base / "check.json"

    def test_fixed_package(self):
        self.assertLess(set(core.FILES), set(pack.FILES))
        self.assertFalse(any("hot-plugins" in path or path.startswith(("src/", "third_party/"))
                             for path in core.FILES))
        self.assertTrue({"v2/model.py", "v2/tests/test_core_flow.py", "v2/core_check.py",
                         "LICENSE", "LICENSE-GPL-3.0", "LICENSE-PERSONAL.md", "LICENSE-SCOPE.json", "THIRD_PARTY_NOTICES.md"} <= set(core.FILES))
        self.assertFalse({"v2/plugins.py", "v2/serve.py", "v2/manager.py", "v2/requirements.txt"}
                         & set(core.FILES))
        info = pack._build(self.archive, pack.ROOT, core.FILES)
        self.assertEqual(info["sha256"], pack.digest(core.checked(self.archive)))
        with self.assertRaises(ValueError):
            pack.verify(self.archive)

    def test_changed_payload_never_runs_or_installs(self):
        data = {name: pack.source_bytes(pack.ROOT / name) for name in core.FILES}
        data["v2/core_check.py"] = b"raise AssertionError()"
        changed = pack._encode(data, core.FILES)
        self.archive.write_bytes(changed)
        self.archive.with_suffix(".zip.sha256").write_bytes(pack.checksum(self.archive, changed))
        with self.assertRaises(ValueError):
            core.install(self.store, self.archive)
        self.assertFalse(self.store.exists())

    def test_evidence_and_recovery(self):
        root = self.base / "source"
        for name in core.FILES:
            path = root / name
            path.parent.mkdir(exist_ok=True, parents=True)
            path.write_bytes(b"fixture")
        with patch.object(pack, "ROOT", root):
            keys = []
            for number in (1, 2):
                archive = self.base / (str(number) + ".zip")
                (root / "v2/model.py").write_bytes(str(number).encode())
                key = pack._build(archive, root, core.FILES)["sha256"]
                core.install(self.store, archive)
                report = dict(schema=1, edition="core", package_sha256=key, offline_passed=True,
                              files=len(core.FILES), suite=dict(status="passed", skipped=1))
                self.report.write_text(json.dumps(report))
                with self.assertRaises(ValueError):
                    core.activate(self.store, key, self.report)
                report["suite"]["skipped"] = 0
                self.report.write_text(json.dumps(report))
                self.assertEqual(core.activate(self.store, key, self.report)["current"], key)
                keys.append(key)
            path = core.versions.active_root(self.store)
            (path / "model.py").write_bytes(b"damaged")
            with self.assertRaises(ValueError):
                core.versions.active_root(self.store)
            self.assertEqual(core.versions.rollback(self.store)["current"], keys[0])
            self.assertEqual((core.versions.active_root(self.store) / "model.py").read_bytes(), b"1")
