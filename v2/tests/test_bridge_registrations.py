"""Use synthetic local descriptors only. No network, applications or real grants."""
import hashlib
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import bridge_registrations as api


class Registrations(unittest.TestCase):
    def setUp(self):
        self.home = Path(self.enterContext(TemporaryDirectory())).resolve()
        self.enterContext(patch.object(Path, "home", return_value=self.home))
        self.enterContext(patch("socket.create_connection", side_effect=AssertionError("no sockets")))
        self.enterContext(patch.object(api.session, "exchange", side_effect=AssertionError("no queries")))
        self.root = self.home / "NX"
        self.root.mkdir()
        self.identity = api.session.installation(self.root)
        self.folder = self.home / ".nxak-v2"

    def put(self, index, **changes):
        secret = "%064x" % index
        profile = "res" + hashlib.sha256(bytes.fromhex(secret)).hexdigest()[:24]
        data = dict(secret=secret, pid=42, installation_id=self.identity, protocol=2, port=12345)
        data.update(changes)
        self.folder.mkdir(exist_ok=True)
        api.session.channel.state_path(profile).write_bytes(json.dumps(data).encode())
        return profile

    def reject(self):
        with self.assertRaisesRegex(ValueError, "^unverified_resident_registrations$"):
            api.snapshot(self.root, 42)

    def test_sorted_and_scoped(self):
        self.assertEqual(api.snapshot(self.root, 42), ())
        first = self.put(1)
        second = self.put(2)
        self.put(3, pid=43)
        self.put(4, installation_id="0"*16)
        (self.folder / "live-default.json").write_bytes(b"not a resident descriptor")
        self.assertEqual(api.snapshot(self.root, 42), tuple(sorted([first, second])))
        self.assertEqual(api.snapshot(self.root, 44), ())

    def test_unclassifiable_including_foreign(self):
        self.put(1)
        for change in (dict(pid=None), dict(pid=True), dict(pid=0), dict(pid=2147483648),
                       dict(protocol=2.0), dict(protocol=1), dict(extra=1),
                       dict(installation_id="other"), dict(secret="f"*64),
                       dict(installation_id="0"*16, port=0), dict(pid=43, secret="bad")):
            with self.subTest(change=change):
                self.put(2, **change)
                self.reject()
        path = api.session.channel.state_path(self.put(2))
        data = json.loads(path.read_bytes())
        del data["pid"], data["protocol"]
        path.write_bytes(json.dumps(data).encode())
        self.reject()

    def test_invalid_files(self):
        path = api.session.channel.state_path(self.put(1))
        raw = path.read_bytes()
        for content in (b"", b"{}", b"[]", b"\xff", raw.ljust(1025), b'{"pid":42,' + raw[1:]):
            path.write_bytes(content)
            self.reject()
        path.write_bytes(raw)
        (self.home / "alias").hardlink_to(path)
        self.reject()
        path.unlink()
        path.mkdir()
        self.reject()

    def test_invalid_profile_and_incomplete_file(self):
        self.folder.mkdir()
        for name in ("live-res.json", "live-resABC.json", "live-respartial.tmp"):
            path = self.folder / name
            path.write_bytes(b"{}")
            self.reject()
            path.unlink()

    def test_bound_includes_other_processes(self):
        for i in range(32):
            self.put(i, pid=43)
        self.assertEqual(api.snapshot(self.root, 42), ())
        self.put(32)
        self.reject()

    def test_changed_during_scan(self):
        self.put(1)
        original = api.session.endpoint

        def changed(*args):
            result = original(*args)
            self.put(2)
            return result

        with patch.object(api.session, "endpoint", side_effect=changed):
            self.reject()

    def test_bad_selection(self):
        for pid in (False, 0, -1, 2147483648, "42"):
            with self.assertRaises(ValueError):
                api.snapshot(self.root, pid)
        for root in (Path("relative"), self.home / "missing", None):
            with self.assertRaises(ValueError):
                api.snapshot(root, 42)


if __name__ == "__main__":
    unittest.main()
