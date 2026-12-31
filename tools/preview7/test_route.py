from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import route


class Standalone(unittest.TestCase):
    def test_no_store_is_v2(self):
        with patch.dict(sys.modules, {"legacy_roller": None, "nx_mcp": None}):
            engine, reply = route.invoke(None, {"surface_speed_mm_s": -50})
        self.assertEqual(engine, "v2")
        self.assertEqual(reply["result"]["travel_mm"], -100)

    def test_unknown_field(self):
        with self.assertRaises(ValueError):
            route.invoke(None, {"duration_ms": 1000})

    def test_stale_session(self):
        with self.assertRaises(ValueError):
            route.invoke(None, {}, pinned={"v2": "obsolete"})

    def test_v2_only(self):
        with tempfile.TemporaryDirectory() as folder:
            store = Path(folder).resolve()
            self.assertEqual(route.initialize(store)["engine"], "v2")
            self.assertEqual(route.invoke(store, {})[0], "v2")
            with self.assertRaises(FileExistsError):
                route.initialize(store)
            (store / "roller-route.json").write_bytes(b'{"engine":"v1"}')
            with self.assertRaises(ValueError):
                route.invoke(store, {})

    def test_broken_route(self):
        with tempfile.TemporaryDirectory() as folder:
            store = Path(folder).resolve()
            (store / "roller-route.json").write_bytes(b'{"engine":"v2"}')
            with self.assertRaises(ValueError):
                route.invoke(store, {})
