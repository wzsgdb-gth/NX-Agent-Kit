"""Offline variant generation and preview. No NX process or client needed."""
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from unittest import TestCase

import background_batch as batch
import family70
import manager

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "examples/parametric-parts.json"


class Family(TestCase):
    def setUp(self):
        self.hub = batch.read_input(SOURCE)[1]

    def test_edit_family(self):
        items = json.loads(family70.family(self.hub, [{}, {"od": 112}]))
        self.assertEqual(items[0], self.hub)
        self.assertEqual(self.hub["params"]["variables"]["od"], 100)
        self.assertAlmostEqual(batch.normalize(items[1])["expected_mm3"], 131821.22774462771)

    def test_reject_bad_edits(self):
        for edits in ([], [{}]*13, [None], [{"typo": 112}], [{"height": 99}],
                      [{}, {"od": 100.0}], [{"od": 60}], [{"od": False}]):
            with self.subTest(edits=edits), self.assertRaises(ValueError):
                family70.family(self.hub, edits)

    def test_manager_and_cli(self):
        rows = manager.run("parametric", selected="not-an-installation").rows
        self.assertEqual(len(rows), 4)
        self.assertEqual(json.loads(rows[1][1]), self.hub["params"]["variables"])
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "out.json"
            variants = Path(tmp) / "changes.json"
            variants.write_bytes(b'[{},{"od":112}]')
            cmd = [sys.executable, "-B", "-S", str(ROOT / "family70.py"), str(SOURCE),
                   "--variants", str(variants), "--item", "2", "--out", str(path)]
            def invoke():
                return subprocess.run(cmd, cwd=tmp, capture_output=True, timeout=20)
            self.assertEqual(json.loads(invoke().stdout), batch.preview(path))
            path.write_bytes(b"previous")
            self.assertNotEqual(invoke().returncode, 0)
            self.assertEqual(path.read_bytes(), b"previous")
            variants.write_bytes(b'[{"od":112},{"od":40}]')
            cmd[-1] = str(Path(tmp) / "invalid.json")
            self.assertNotEqual(invoke().returncode, 0)
            self.assertFalse(Path(cmd[-1]).exists())
