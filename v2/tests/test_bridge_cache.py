import hashlib
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

import adapt_local
import bridge_cache as cache


class BridgeCache(TestCase):
    def setUp(self):
        self.base = Path(self.enterContext(TemporaryDirectory())).resolve()
        self.store = self.base / "cache"
        self.store.mkdir()
        self.root = self.base / "NX"
        self.enterContext(patch.dict(os.environ, SystemRoot=str(self.base)))
        for path in [self.base / "Microsoft.NET/Framework64/v4.0.30319/csc.exe",
                     self.root / "NXBIN/ugraf.exe",
                     *(self.root / "NXBIN/managed" / name for name in
                       ("NXOpen.dll", "NXOpen.Utilities.dll", "NXOpen.UF.dll"))]:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(path.name.encode())
        self.row = dict(root=str(self.root), fingerprint="a"*64, version="1872", runner_present=True)
        self.enterContext(patch.object(adapt_local.model.dispatch.compat_inventory, "scan",
                                       return_value=[self.row]))
        self.enterContext(patch.object(adapt_local.session_route, "select",
                                       return_value=(self.row, dict(pid=8, started="123"))))
        self.enterContext(patch("subprocess.Popen", side_effect=AssertionError("no process")))
        self.digest = hashlib.sha256(b"fixture").hexdigest()

    def prepare(self, channel):
        route, _ = adapt_local.resolve(channel, [])
        key = route["build_key"]
        if channel == "preview":
            folder = self.store / key
            folder.mkdir()
            dll = folder / cache.preview_ready.DLL
            dll.write_bytes(b"fixture")
            data = cache.preview_ready.record(self.row, key, dll)
            (folder / "preview.json").write_text(json.dumps(data))
            return route, dll, None

        bridge = cache.readonly_ready.bridge
        inputs = bridge.compiler.inputs(bridge.inputs(self.row), stamped=True)
        snapshot = bridge.compiler.snapshot(inputs)
        folder = self.store / ("ro-" + key)
        sub = folder / ("ro-" + snapshot[:8] + "-fixture")
        sub.mkdir(parents=True)
        stamp = "b" * 32
        dll = sub / ("NxakReadOnly_" + stamp + ".dll")
        dll.write_bytes(b"fixture")
        (sub / "BuildStamp.cs").write_bytes((
            'internal static class NxakBuildStamp { internal const string Id = "' +
            stamp + '"; }').encode())
        marker = dict(protocol=bridge.PROTOCOL, directory=sub.name, build_id=stamp,
                      fingerprint=self.row["fingerprint"], dll_sha256=self.digest,
                      original_inputs=snapshot, build_key=cache.build_key.identity(inputs))
        record = dict(measure=False, root=str(self.root), version=self.row["version"],
                      inputs=snapshot, dll_sha256=self.digest, build_id=stamp)
        (folder / "candidate.json").write_text(json.dumps(marker))
        (sub / "build.json").write_text(json.dumps(record))
        return route, dll, stamp

    def test_both_channels_read_only_and_exact_digest(self):
        for channel in ("readonly", "preview"):
            route, dll, stamp = self.prepare(channel)
            before = {p: p.stat().st_mtime_ns for p in self.store.rglob("*")}
            self.assertEqual(cache.inspect(route, self.store, self.digest),
                             dict(dll=str(dll), build_id=stamp, dll_sha256=self.digest))
            for wrong in (self.digest.upper(), "0"*64, None):
                with self.assertRaises(ValueError):
                    cache.inspect(route, self.store, wrong)
            self.assertEqual(before, {p: p.stat().st_mtime_ns for p in self.store.rglob("*")})
            dll.write_bytes(b"changed")
            with self.assertRaises(ValueError):
                cache.inspect(route, self.store, self.digest)

    def test_reject_changed_inputs_or_extra_files(self):
        routes = [self.prepare(channel) for channel in ("readonly", "preview")]
        for route, dll, _ in routes:
            extra = dll.parent / "other"
            extra.touch()
            with self.assertRaises(ValueError):
                cache.inspect(route, self.store, self.digest)
            extra.unlink()
        (self.root / "NXBIN/managed/NXOpen.dll").write_bytes(b"update")
        for route, _, _ in routes:
            with self.assertRaises(ValueError):
                cache.inspect(route, self.store, self.digest)

    def test_missing_redirected_or_malformed(self):
        route, dll, _ = self.prepare("preview")
        for store in (Path("cache"), self.base / "missing", self.root / ".." / "cache", self.root):
            with self.assertRaises(ValueError):
                cache.inspect(route, store, self.digest)
        self.assertFalse((self.base / "missing").exists())
        for bad in (dict(route, channel="background"), dict(route, build_key="../cache"), {}):
            with self.assertRaises(ValueError):
                cache.inspect(bad, self.store, self.digest)
        (self.base / "alias").hardlink_to(dll.parent / "preview.json")
        with self.assertRaises(ValueError):
            cache.inspect(route, self.store, self.digest)
