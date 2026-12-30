"""Bridge reuse policy across installations and previous packages."""
import json
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

import bridge_inventory as inventory
from resident import build_key

api = inventory.bridge


class Inventory(TestCase):
    def setUp(self):
        self.base = Path(self.enterContext(TemporaryDirectory())).resolve()
        self.store = self.base / "store"
        self.store.mkdir()
        self.row = dict(root=str(self.base), fingerprint="1"*64, version="1872")
        self.scan = self.enterContext(patch.object(api.local.compat_inventory, "scan", return_value=[self.row]))
        self.live = self.enterContext(patch.object(api.lifecycle, "check", side_effect=AssertionError))
        self.start = self.enterContext(patch.object(api.compiler, "build", side_effect=AssertionError))
        self.files = []
        for name in ("NXBIN/ugraf.exe", "system/csc.exe", "managed/NXOpen.dll",
                     "managed/NXOpen.Utilities.dll", "current/v2/resident/Bridge.cs",
                     "current/v2/resident/NxPlugin.cs"):
            p = self.base / name
            p.parent.mkdir(exist_ok=True, parents=True)
            p.write_bytes(name.encode())
            self.files.append(p)
        self.enterContext(patch.object(api.compiler, "inputs", return_value=self.files))

    def candidate(self, key="a"*32, legacy=False):
        folder = self.store / key
        old = self.base / "old"
        src = old / "v2/resident"
        src.mkdir(parents=True, exist_ok=True)
        probe = old / "tools/preview2/bridge_probe.py"
        probe.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(api.compiler.__file__, probe)
        saved = self.files[:4]
        for path in self.files[-2:]:
            saved.append(Path(shutil.copyfile(path, src / path.name)))
        original = api.compiler.snapshot(saved)
        sub = "ro-" + original[:8] + "-folder"
        d = folder / sub
        d.mkdir(parents=True)
        dll = d / ("NxakReadOnly_" + key + ".dll")
        dll.write_bytes(b"test")
        record = dict(measure=False, root=str(self.base), version="1872",
                      build_id=key, inputs=original, dll_sha256=api.compiler.digest(dll))
        marker = dict(protocol=api.PROTOCOL, build_id=key, directory=sub,
                      fingerprint=self.row["fingerprint"], dll_sha256=record["dll_sha256"])
        if not legacy:
            marker.update(build_key=build_key.identity(saved), original_inputs=original)
        (folder / "candidate.json").write_text(json.dumps(marker))
        (d / "build.json").write_text(json.dumps(record))
        return old

    def check(self, **kwargs):
        return inventory.inspect([], self.store, **kwargs)

    def test_moved_package(self):
        old = self.candidate()
        (old / "v2/resident/Bridge.cs").write_bytes(b"old package no longer required")
        report = self.check()
        self.assertEqual(report["next_action"], "review_candidate")
        self.assertFalse(report["heartbeat_checked"])
        self.assertFalse(report["write_authorized"])
        self.files[-1].write_bytes(b"new code")
        self.assertEqual(self.check()["rejected_count"], 1)

    def test_static_inventory_requires_one_matching_layout(self):
        legacy = self.base / "UGII/ugraf.exe"
        legacy.parent.mkdir()
        legacy.write_bytes(b"legacy")
        self.files[0] = legacy
        self.candidate()
        # A stub that accepts both layouts must not count as a unique match.
        self.assertEqual(self.check()["rejected_count"], 1)
        def paths(row, *, stamped):
            return [Path(row["executable"]), *self.files[1:]]
        with patch.object(api.compiler, "inputs", side_effect=paths):
            self.assertEqual(self.check()["next_action"], "review_candidate")
            with self.assertRaises(ValueError):
                inventory._match(dict(self.row, executable=str(self.base / "NXBIN/ugraf.exe")),
                                 self.store / ("a" * 32), None, True)

    def test_legacy_requires_origin(self):
        origin = self.candidate(legacy=True)
        self.assertEqual(self.check()["rejected_count"], 1)
        self.assertEqual(self.check(origin=origin)["next_action"], "review_candidate")
        (origin / "tools/preview2/bridge_probe.py").write_bytes(b"different compiler")
        self.assertEqual(self.check(origin=origin)["rejected_count"], 1)

    def test_legacy_source_changed(self):
        origin = self.candidate(legacy=True)
        (origin / "v2/resident/Bridge.cs").write_bytes(b"modified")
        self.assertEqual(self.check(origin=origin)["rejected_count"], 1)

    def test_multiple(self):
        self.assertEqual(self.check()["next_action"], "prepare_in_new_directory")
        self.candidate()
        self.candidate("b"*32)
        self.assertEqual(self.check()["next_action"], "choose_candidate")
        other = dict(self.row, root=str(self.store), fingerprint="2"*64)
        self.scan.return_value = [self.row, other]
        report = self.check()
        self.assertEqual(report["next_action"], "choose_installation")
        self.assertEqual(report["installations"][1]["candidates"], [])

    def test_installation_changed(self):
        self.candidate()
        self.row["fingerprint"] = "3"*64
        self.assertEqual(self.check()["unmatched_count"], 1)

    def test_report_not_bound(self):
        self.candidate()
        path = self.base / "wrong.json"
        for key in ("a"*32, "b"*32):
            path.write_text(json.dumps({"build_id": key}))
            with self.assertRaises(ValueError):
                self.check(reports=[path])

    def test_ambiguous_copy(self):
        self.candidate()
        shutil.copytree(self.store / ("a"*32), self.store / "copy")
        with self.assertRaises(ValueError):
            self.check()

    def test_changed_while_scanning(self):
        self.scan.side_effect = [[self.row], []]
        with self.assertRaises(ValueError):
            self.check()
