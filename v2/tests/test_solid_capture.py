"""Synthetic parts and stubbed NX runner. Never start NX."""
import ast
import hashlib
import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
from types import SimpleNamespace as Obj
from unittest import TestCase
from unittest.mock import Mock, patch

import solid_capture as capture
import solid_journal as journal


class Capture(TestCase):
    def setUp(self):
        self.base = Path(self.enterContext(TemporaryDirectory())).resolve()
        self.root = self.base / "NX 1872"
        self.runner = self.root / "NXBIN/run_journal.exe"
        self.runner.parent.mkdir(parents=True)
        self.runner.write_bytes(b"offline fixture")
        self.source = self.base / "零件.PRT"
        self.source.write_bytes(b"part")
        self.data = dict(count=1, bodies=[dict(tag="15", name="one", solid=True, faces=6,
                         edges=12, volume_mm3=1000.0, area_mm2=600.0, mass_kg=0.00785)])
        self.raw = json.dumps(self.data).encode()
        self.enterContext(patch.object(capture.files, "load_enum", return_value="1,0,2,3,4"))
        self.environment = self.enterContext(patch.object(capture.nx_process, "environment",
                                                           side_effect=lambda *_: {"fixture": "1"}))
        self.run = self.enterContext(patch.object(subprocess, "run", side_effect=self.fake))
        self.enterContext(patch.object(subprocess, "Popen", side_effect=AssertionError("offline only")))

    def fake(self, command, *, cwd, env, **options):
        self.folder = cwd
        self.assertEqual(command, [str(self.runner), str(cwd / "solid_journal.py")])
        self.environment.assert_called_with(self.root, cwd)
        self.assertEqual(env, dict(fixture="1", NXAK_LOAD_ENUM="1,0,2,3,4",
                                   NXAK_PRT_HASH=hashlib.sha256(b"part").hexdigest()))
        self.assertTrue(options["check"])
        self.assertEqual(options["timeout"], 120)
        self.assertEqual({p.name for p in cwd.iterdir()},
                         {"input.prt", "measure_journal.py", "solid_journal.py", "solid_probe.py"})
        journal._check_input(cwd / "input.prt", env["NXAK_PRT_HASH"])
        for script in cwd.glob("*.py"):
            ast.parse(script.read_bytes(), feature_version=(3, 7))
        (cwd / "result.json").write_bytes(self.raw)

    def test_one_copy(self):
        identity = capture.files._snapshot(self.source)
        self.assertEqual(capture.capture(self.root, self.source), (identity, self.data))
        self.run.assert_called_once()
        self.assertEqual(identity, capture.files._snapshot(self.source))
        self.assertFalse(self.folder.exists())

    def test_ugii_runner(self):
        alternate = self.root / "UGII/run_journal.exe"
        alternate.parent.mkdir()
        self.runner.rename(alternate)
        self.runner = alternate
        self.test_one_copy()

    def test_invalid_inputs(self):
        for root, part in [(Path("relative"), self.source), (self.root, Path("test.prt")),
                           (self.root, self.runner), (self.root, self.base / "missing.prt")]:
            with self.assertRaises(ValueError):
                capture.capture(root, part)
        self.runner.write_bytes(b"")
        with self.assertRaises(ValueError):
            capture.capture(self.root, self.source)
        self.run.assert_not_called()

    def test_invalid_report(self):
        for raw in (b"{}", b'{"count":0,"count":0,"bodies":[]}', b" "*(capture.LIMIT+1),
                    b'{"count":1,"bodies":[]}', b'{"count":true,"bodies":[]}'):
            self.raw = raw
            with self.assertRaises(ValueError):
                capture.capture(self.root, self.source)
            self.assertFalse(self.folder.exists())

    def test_changed_files(self):
        def change(command, **kwargs):
            self.fake(command, **kwargs)
            target = path if path is not None else kwargs["cwd"] / "input.prt"
            target.write_bytes(target.read_bytes() + b"changed")

        self.run.side_effect = change
        for path in (None, self.runner, self.source):
            with self.assertRaises(ValueError):
                capture.capture(self.root, self.source)
            self.assertFalse(self.folder.exists())
        self.assertEqual(self.run.call_count, 3)

    def test_timeout_never_retries(self):
        self.run.side_effect = subprocess.TimeoutExpired("fixture", 120)
        with self.assertRaisesRegex(ValueError, "timeout_no_retry"):
            capture.capture(self.root, self.source)
        self.run.assert_called_once()

    def test_journal_guards(self):
        with self.assertRaises(ValueError):
            journal._check_input(self.source, "different")
        status = Obj(NumberUnloadedParts=0, Dispose=Mock())
        part = Obj(FullPath=str(self.source), PartUnits=1, ComponentAssembly=Obj(RootComponent=None))
        parts = Obj(Work=None, Display=None, LoadOptions=Obj())

        def open_part(path):
            self.assertEqual(parts.LoadOptions.ComponentsToLoad, 3)
            self.assertEqual(path, str(self.source))
            parts.Work = parts.Display = part
            return part, status

        parts.OpenDisplay = Mock(side_effect=open_part)
        self.assertIs(journal._open(parts, self.source, 3, 1), part)
        with self.assertRaises(ValueError):
            journal._open(parts, self.source, 3, 1)
        parts.OpenDisplay.assert_called_once()
        for units, assembly, unloaded in [(2, None, 0), (1, object(), 0), (1, None, 1)]:
            parts.Work = parts.Display = None
            part.PartUnits, part.ComponentAssembly.RootComponent = units, assembly
            status.NumberUnloadedParts = unloaded
            with self.assertRaises(ValueError):
                journal._open(parts, self.source, 3, 1)
        self.assertEqual(status.Dispose.call_count, 4)
