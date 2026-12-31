"""Offline recovery of a cached bridge without executing or replacing a DLL."""
import hashlib
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import adapt_local
import bridge_cache
import bridge_registrations
import bridge_repair


CHANNELS = ("readonly", "preview")


def digest(data):
    return hashlib.sha256(data).hexdigest()


class Repair(unittest.TestCase):
    def setUp(self):
        self.base = Path(self.enterContext(TemporaryDirectory())).resolve()
        self.enterContext(patch.object(Path, "home", return_value=self.base))
        self.enterContext(patch("subprocess.Popen", side_effect=AssertionError("no processes")))
        self.enterContext(patch("socket.create_connection", side_effect=AssertionError("no sockets")))
        self.root = self.base / "NX 1872"
        self.root.mkdir()
        self.roots = [self.root]
        self.row = dict(root=str(self.root), fingerprint="f"*64, version="1872", runner_present=True)
        self.process = dict(pid=32, started="630000000000000000")
        self.routes = {}
        self.stores = {}
        self.original = b"initial bridge bytes"
        self.replacement = b"rebuilt bridge bytes"
        self.compiled = []
        for channel in CHANNELS:
            self.routes[channel] = dict(
                adapt_local.FLAGS, status="selected", channel=channel, process=self.process,
                installation=self.row, binding=digest(channel.encode()), build_key=digest(("key"+channel).encode()))
            self.stores[channel] = self.base / (channel+" cache")
            self.stores[channel].mkdir()
            self.write_dll(channel, self.stores[channel], self.original)
        self.resolve = self.enterContext(patch.object(adapt_local, "resolve", side_effect=self.select))
        self.run_bridge = self.enterContext(patch.object(adapt_local, "run", side_effect=self.prepare))
        self.inspect = self.enterContext(patch.object(bridge_cache, "inspect", side_effect=self.check_cache))
        self.snapshot = self.enterContext(patch.object(bridge_registrations, "snapshot", return_value=()))

    def select(self, channel, roots, **kwargs):
        self.assertEqual(roots, self.roots)
        if channel not in self.routes:
            raise ValueError("unavailable")
        return self.routes[channel].copy(), [self.row.copy()]

    def dll(self, channel, store):
        key = self.routes[channel]["build_key"]
        if channel == "readonly":
            return store / ("ro-"+key) / "ro-12345678-test" / ("NxakReadOnly_"+("a"*32)+".dll")
        return store / key / "NxakPreview079.dll"

    def write_dll(self, channel, store, data):
        dll = self.dll(channel, store)
        dll.parent.mkdir(parents=True, exist_ok=True)
        with dll.open("xb") as stream:
            stream.write(data)
        return dll

    def check_cache(self, route, store, sha256):
        channel = route["channel"]
        dll = self.dll(channel, store)
        if not dll.is_file() or digest(dll.read_bytes()) != sha256:
            raise ValueError("mismatch")
        return dict(dll=str(dll), dll_sha256=sha256, build_id="a"*32 if channel == "readonly" else None)

    def prepare(self, channel, roots, *, store, binding, **kwargs):
        route = self.routes[channel]
        self.assertEqual(binding, route["binding"])
        self.assertEqual(roots, self.roots)
        self.assertTrue(store.is_absolute() and store.is_dir())
        dll = self.dll(channel, store)
        created = not dll.exists()
        if created:
            self.assertNotEqual(store, self.stores[channel])
            self.write_dll(channel, store, self.replacement)
            self.compiled.append(dll)
        artifact = dict(build_key=route["build_key"], created=created,
                        **self.check_cache(route, store, digest(dll.read_bytes())))
        return dict(route, status="prepared", artifact=artifact)

    def repair(self, channel, sha=None, **changes):
        options = dict(pid=self.process["pid"], fingerprint=self.row["fingerprint"])
        options.update(changes)
        return bridge_repair.repair(channel, self.roots, self.stores[channel],
                                    self.routes[channel]["binding"], sha, **options)

    def check_result(self, channel, report, data, created):
        self.assertEqual(report["status"], "prepared")
        self.assertIsInstance(report["store"], str)
        store = Path(report["store"])
        self.assertTrue(store.is_absolute())
        artifact = report["artifact"]
        self.assertIs(artifact["created"], created)
        self.assertEqual(artifact["build_key"], self.routes[channel]["build_key"])
        self.assertEqual(artifact["dll_sha256"], digest(data))
        self.assertEqual(Path(artifact["dll"]), self.dll(channel, store))
        self.assertEqual(Path(artifact["dll"]).read_bytes(), data)
        return store

    def test_matching_pinned_original(self):
        for channel in CHANNELS:
            with self.subTest(channel=channel):
                result = self.repair(channel, digest(self.original))
                store = self.check_result(channel, result, self.original, False)
                self.assertEqual(store, self.stores[channel])
        self.assertEqual(self.compiled, [])

    def test_corrupt_original_recovers_and_reuses(self):
        for channel in CHANNELS:
            with self.subTest(channel=channel):
                store = self.stores[channel]
                original = self.dll(channel, store)
                original.write_bytes(b"damaged")
                before = original.stat()
                first = self.repair(channel, digest(self.original))
                rebuilt = self.check_result(channel, first, self.replacement, True)
                self.assertNotEqual(rebuilt, store)
                second = self.repair(channel, digest(self.original))
                self.assertEqual(self.check_result(channel, second, self.replacement, False), rebuilt)
                self.assertEqual(original.read_bytes(), b"damaged")
                self.assertEqual(original.stat().st_mtime_ns, before.st_mtime_ns)
                self.assertEqual(original.stat().st_ino, before.st_ino)
        self.assertEqual(len(self.compiled), 2)

    def test_without_digest_never_trust_original(self):
        for channel in CHANNELS:
            with self.subTest(channel=channel):
                report = self.repair(channel)
                rebuilt = self.check_result(channel, report, self.replacement, True)
                self.assertNotEqual(rebuilt, self.stores[channel])
                self.assertEqual(self.dll(channel, self.stores[channel]).read_bytes(), self.original)

    def test_registration_blocks_repair(self):
        self.snapshot.return_value = ("res" + "b"*24,)
        for channel in CHANNELS:
            with self.subTest(channel=channel), self.assertRaises(ValueError):
                self.repair(channel)
        self.run_bridge.assert_not_called()
        self.snapshot.assert_called_with(self.root, self.process["pid"])

    def test_wrong_binding_or_channel(self):
        for channel in (*CHANNELS, "background"):
            with self.subTest(channel=channel), self.assertRaises(ValueError):
                bridge_repair.repair(channel, self.roots, self.stores["preview"], "0"*64)
        self.run_bridge.assert_not_called()

    def test_partial_and_corrupt_slots_preserved(self):
        slots = bridge_repair.bridge_slots
        channel = "preview"
        paths = slots.locations(self.stores[channel], self.routes[channel])
        paths[0].mkdir()
        first = self.repair(channel)
        self.assertEqual(Path(first["store"]), paths[1])
        self.dll(channel, paths[1]).write_bytes(b"damaged")
        second = self.repair(channel)
        self.assertEqual(Path(second["store"]), paths[2])
        self.assertEqual(self.dll(channel, paths[1]).read_bytes(), b"damaged")
        self.assertFalse(list(paths[0].iterdir()))
        self.assertEqual(len(self.compiled), 2)

    def test_exhausted_and_nested(self):
        channel = "preview"
        paths = bridge_repair.bridge_slots.locations(self.stores[channel], self.routes[channel])
        for path in paths:
            path.mkdir()
        with self.assertRaisesRegex(ValueError, "review_full_cache"):
            self.repair(channel)
        self.stores[channel] = paths[0]
        with self.assertRaisesRegex(ValueError, "check_cache_location"):
            self.repair(channel)
        self.run_bridge.assert_not_called()

    def test_registration_arrives_during_compile(self):
        self.snapshot.side_effect = [(), (), ("res" + "d"*24,)]
        with self.assertRaisesRegex(ValueError, "inspect_existing_grant"):
            self.repair("readonly")
        self.assertEqual(len(self.compiled), 1)
        self.assertFalse(list(self.base.rglob("slot.json")))

    def test_process_change_leaves_no_completed_marker(self):
        channel = "preview"
        route = self.routes[channel]
        other = dict(route, process=dict(self.process, started="630000000000000001"))
        self.resolve.side_effect = [(route, [self.row]), (other, [self.row])]
        with self.assertRaisesRegex(ValueError, "recheck_target"):
            self.repair(channel)
        self.assertFalse(list(self.base.rglob("slot.json")))

    def test_prepare_failure_preserves_original(self):
        self.run_bridge.side_effect = ValueError("compiler failed")
        for channel in CHANNELS:
            with self.subTest(channel=channel), self.assertRaises(ValueError):
                self.repair(channel)
            self.assertEqual(self.dll(channel, self.stores[channel]).read_bytes(), self.original)
        self.assertEqual(self.run_bridge.call_count, 2)


if __name__ == "__main__":
    unittest.main()
