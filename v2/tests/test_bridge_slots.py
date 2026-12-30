"""Synthetic route and marker checks. No NX, compiler, process or network."""
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import bridge_slots as slots


class Slots(unittest.TestCase):
    def setUp(self):
        self.store = Path(self.enterContext(TemporaryDirectory())).resolve()
        self.route = dict(status="selected", channel="readonly", build_key="a"*64,
                          installation=dict(root=str(self.store / "NX"), fingerprint="b"*64),
                          process=dict(pid=123, started="111"))
        self.sha = "c"*64
        self.folder = slots.locations(self.store, self.route)[0]
        self.path = self.folder / slots.MARKER

    def prepare(self):
        self.folder.mkdir()
        slots.seal(self.folder, self.route, self.sha)
        return self.path.read_bytes()

    def test_bounded_deterministic_children(self):
        paths = slots.locations(self.store, self.route)
        self.assertEqual(len(paths), 8)
        self.assertEqual(len(set(paths)), 8)
        self.assertTrue(all(p.parent == self.store and "a"*16 in p.name for p in paths))
        self.assertEqual(paths, slots.locations(self.store, dict(self.route, process=None)))
        other = slots.locations(self.store, dict(self.route, channel="preview"))
        self.assertTrue(set(paths).isdisjoint(other))
        self.assertFalse(list(self.store.iterdir()))

    def test_exclusive_and_portable(self):
        raw = self.prepare()
        data = json.loads(raw)
        self.assertEqual(set(data), {"protocol", "channel", "build_key", "fingerprint", "dll_sha256"})
        self.assertNotIn(str(self.store), str(data))
        self.assertNotIn("pid", str(data))
        with self.assertRaises(ValueError):
            slots.seal(self.folder, self.route, "d"*64)
        self.assertEqual(self.path.read_bytes(), raw)
        self.assertEqual(slots.read(self.folder, dict(self.route, process=None)), self.sha)

    def test_prefix_collisions_never_match(self):
        self.prepare()
        other = dict(self.route, build_key="a"*16+"e"*48)
        self.assertEqual(slots.locations(self.store, other)[0], self.folder)
        for route in [other, dict(self.route, channel="preview"),
                      dict(self.route, installation=dict(fingerprint="d"*64))]:
            with self.assertRaises(ValueError):
                slots.read(self.folder, route)

    def test_malformed_marker(self):
        raw = self.prepare()
        data = json.loads(raw)
        invalid = [b"", b"\xff", b"[]", raw.ljust(1025), b'{"channel":"readonly",'+raw[1:],
                   json.dumps(dict(data, pid=1)).encode(), json.dumps(dict(data, dll_sha256="C"*64)).encode()]
        invalid.extend(json.dumps({k:v for k,v in data.items() if k != key}).encode() for key in data)
        for value in invalid:
            self.path.write_bytes(value)
            with self.assertRaises(ValueError):
                slots.read(self.folder, self.route)

    def test_invalid_route_or_digest_no_marker(self):
        self.folder.mkdir()
        for route in (None, {}, dict(self.route, channel="background"), dict(self.route, installation={}),
                      dict(self.route, build_key="bad"), dict(self.route, installation=dict(fingerprint=False))):
            with self.assertRaises(ValueError):
                slots.seal(self.folder, route, self.sha)
        for digest in ("a"*63, "a"*65, "A"*64, True, None):
            with self.assertRaises(ValueError):
                slots.seal(self.folder, self.route, digest)
        self.assertFalse(self.path.exists())

    def test_reject_links_or_misdirected_locations(self):
        self.prepare()
        (self.store / "second").hardlink_to(self.path)
        with self.assertRaises(ValueError):
            slots.read(self.folder, self.route)
        with self.assertRaises(ValueError):
            slots.locations(Path("relative"), self.route)
        with self.assertRaises(ValueError):
            slots.seal(self.store, self.route, self.sha)
        with self.assertRaises(ValueError):
            slots.read(self.folder / ".." / self.folder.name, self.route)


if __name__ == "__main__":
    unittest.main()
