from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import route


class Migration(unittest.TestCase):
    def setUp(self):
        self.store = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.file = self.store / "roller-route.json"
        route.change(self.store, "init-v1")

    def test_legacy_ceiling(self):
        with self.assertRaises(ValueError):
            route.invoke(self.store, {})
        with self.assertRaises(ValueError):
            route.change(self.store, "init-v1")
        self.assertEqual(route.invoke(self.store, {}, True)[0], "v1")

    def test_failed_comparison_keeps_v1(self):
        before = self.file.read_bytes()
        with patch.object(route.parity, "compare", side_effect=ValueError), self.assertRaises(ValueError):
            route.change(self.store, "switch-v2")
        self.assertEqual(before, self.file.read_bytes())
        self.assertEqual(route.selected(self.store), "v1")

    def test_busy_and_replace_failure(self):
        lock = self.store / "roller.lock"
        lock.touch()
        with self.assertRaises(FileExistsError):
            route.change(self.store, "switch-v2")
        lock.unlink()
        with patch.object(route.os, "replace", side_effect=OSError), self.assertRaises(OSError):
            route.change(self.store, "switch-v2")
        self.assertEqual(list(self.store.iterdir()), [self.file])
        self.assertEqual(route.selected(self.store), "v1")

    def test_roundtrip(self):
        original = route.invoke(self.store, {}, True)[1]
        self.assertGreaterEqual(route.change(self.store, "switch-v2")["checked"], 72)
        self.assertEqual(route.invoke(self.store, {}), ("v2", original))
        route.change(self.store, "rollback")
        self.assertEqual(route.invoke(self.store, {}, True), ("v1", original))
