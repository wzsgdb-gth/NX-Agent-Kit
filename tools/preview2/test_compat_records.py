"""Compatibility cache tests using temporary directories only."""
from datetime import datetime, timezone
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

if __package__:
    from . import compat_records as cache
else:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import compat_records as cache


A, B = "ab"*32, "cd"*32


class Records(unittest.TestCase):
    def setUp(self):
        self.base = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.store = self.base / "records"

    def get(self, key=A, engine="background"):
        return cache.lookup(self.store, key, engine)

    def save(self, passed=True):
        return cache.record(self.store, A, "background", passed, {"probe": [1, "ok"]})

    def test_missing_does_not_create(self):
        self.assertEqual(self.get(), dict(status="unknown", checked_at=None, evidence=None))
        self.assertFalse(self.store.exists())

    def test_failure_supersedes_success(self):
        success = self.save()
        self.assertEqual(success, self.get())
        self.assertEqual(success["status"], "passed")
        self.assertEqual(datetime.fromisoformat(success["checked_at"]).tzinfo, timezone.utc)
        failure = cache.record(self.store, A, "background", False, {"reason": "timeout"})
        self.assertEqual(failure, self.get())
        self.assertEqual(failure["status"], "failed")
        self.assertEqual(failure["evidence"], {"reason": "timeout"})
        self.assertEqual(len(list(self.store.iterdir())), 1)

    def test_partition_and_replay(self):
        self.save()
        first = next(self.store.iterdir())
        for key, engine in ((B, "background"), (A, "front_host"), (A, "interactive")):
            self.assertEqual(self.get(key, engine)["status"], "unknown")
            cache.record(self.store, key, engine, False, {})
            self.assertEqual(self.get(key, engine)["status"], "failed")
            other = next(p for p in self.store.iterdir() if p != first)
            other.write_bytes(first.read_bytes())
            self.assertEqual(self.get(key, engine)["status"], "unknown")
            other.unlink()
        self.assertEqual(self.get()["status"], "passed")

    def test_damage(self):
        self.save(False)
        path = next(self.store.iterdir())
        raw = path.read_bytes()
        for bad in (b"{}", b"x"*65537, raw[:-1], raw.replace(b"failed", b"passed"),
                    raw.replace(b"probe", b"other"), b'{"status":"passed",'+raw[1:]):
            path.write_bytes(bad)
            self.assertEqual(self.get()["status"], "unknown")

    def test_hardlink(self):
        self.save()
        os.link(next(self.store.iterdir()), self.base / "alias")
        self.assertEqual(self.get()["status"], "unknown")

    def test_invalid_inputs(self):
        for key, engine in ((A.upper(),"background"), (A,"../x"), ("a"*63,"interactive"), (1,"background")):
            with self.assertRaises(ValueError):
                self.get(key, engine)
        for passed, evidence in ((1,{}), (True,[]), (True,{"x":float("nan")}),
                                 (False,{"x":"z"*65536}), (True,{1:2})):
            with self.assertRaises(ValueError):
                cache.record(self.store, A, "background", passed, evidence)
        self.assertFalse(self.store.exists())

    def test_interrupted_publish(self):
        old = self.save(False)
        with patch.object(cache.os, "replace", side_effect=OSError("interrupted")):
            with self.assertRaises(OSError):
                self.save()
        self.assertEqual(self.get(), old)
        self.assertEqual(len(list(self.store.iterdir())), 1)


if __name__ == "__main__":
    unittest.main()
