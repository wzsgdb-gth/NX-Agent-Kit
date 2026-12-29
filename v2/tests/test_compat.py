import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

import compat
import guide
import task_journal
from task_tools import XY


class Menu(TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        home = patch.object(Path, "home", return_value=Path(tmp.name))
        home.start()
        self.addCleanup(home.stop)
        self.calls = {}

        def read(name):
            if name == "nx_part_info":
                return {"body_count": 2}
            self.assertEqual(name, "nx_list_edges:1")
            return {"edges": [1, 2], "partial": False, "snapshot": "a" * 64}

        compat.register(self, read)

    def tool(self):
        def register(fn):
            self.calls[fn.__name__] = fn
            return fn

        return register

    def test_reads(self):
        self.assertEqual(self.calls["nx_inspect"]()["body_count"], 2)
        data = self.calls["nx_edges"]("1", 1)
        self.assertTrue(data["partial"])
        self.assertEqual(data["edges"], [1])
        with self.assertRaises(ValueError):
            self.calls["nx_edges"]("1:2")

    def test_selection_tickets(self):
        for name, args, kind in [
            ("nx_fillet", ["1", [0], 1], "blend"),
            ("nx_legacy_chamfer", ["1", [1], 2], "chamfer"),
            ("nx_legacy_shell", ["1", 0, 1], "shell"),
            ("nx_legacy_hole", ["1", XY(x=3, y=4), 2, 10], "hole"),
            ("nx_mirror_body", ["1", "YZ"], "mirror"),
            ("nx_pattern", ["1", 3, "Z", 5], "linear"),
        ]:
            with self.subTest(name=name):
                fn = self.calls[name]
                with self.assertRaises(ValueError):
                    fn(*args, snapshot="invalid")
                fn(*args, snapshot="a" * 64)
                path = task_journal.ticket()
                job = json.loads(path.read_bytes())["job"]
                self.assertEqual(job["kind"], kind)
                self.assertEqual(job["snapshot"], "a" * 64)
                path.unlink()

    def test_revolve(self):
        pts = [XY(x=x, y=y) for x, y in [(1, 0), (2, 0), (2, 10), (1, 10), (1, 0)]]
        fn = self.calls["nx_legacy_revolve"]
        with self.assertRaises(ValueError):
            fn(pts, XY(x=1.5, y=0), XY(x=0, y=1))
        self.assertAlmostEqual(
            fn(pts, XY(x=0, y=0), XY(x=0, y=1))["expected_mm3"], 94.2477796, places=5
        )

    def test_guide(self):
        for msg, category in [
            ("超时", "uncertain"),
            ("No such thing", "unknown"),
            ("TypeError", "binding"),
            ("selection changed", "selection"),
        ]:
            result = guide.dev_api_errors(msg)
            self.assertEqual(result["category"], category)
            self.assertFalse(result["automatic_retry"])
        self.assertEqual(guide.dev_api_examples("../../private")["examples"], [])
        with self.assertRaises(ValueError):
            guide.dev_api_errors("a" * 257)
