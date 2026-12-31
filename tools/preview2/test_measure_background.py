"""Offline tests for Preview 03. The runner is always simulated."""
from pathlib import Path
from types import SimpleNamespace as Obj
from unittest.mock import patch
import json
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import measure_background as bg
import measure_journal as journal


class Journal(unittest.TestCase):
    def test_enum_fallback(self):
        options = Obj(All=0,LastSet=2,LastFilter=3,SpecifyFilter=4,ValueOf=int)
        self.assertEqual(journal.no_components_value(options, "1,0,2,3,4"), 1)
        for value in ("", "1,1,2,3,4", "1,2,0,3,4"):
            with self.assertRaises(ValueError):
                journal.no_components_value(options, value)
        options.NoneOption = 99
        self.assertEqual(journal.no_components_value(options, ""), 99)

    def test_assembly_rejected(self):
        with self.assertRaises(ValueError):
            journal.geometry(None,None,Obj(ComponentAssembly=Obj(RootComponent=object())))

    def test_solids_and_sheets(self):
        nx = Obj(BasePart=Obj(Units=Obj(Inches=1,Millimeters=2)))
        uf = Obj(ModlGeneral=Obj(AskBoundingBox=lambda tag: tag))
        part = Obj(ComponentAssembly=Obj(RootComponent=None), PartUnits=1,
                   Bodies=[Obj(IsSolidBody=False)])
        self.assertIsNone(journal.geometry(nx,uf,part)["bounds"])
        part.Bodies += [Obj(IsSolidBody=True,Tag=box)
                        for box in [[0,0,0,1,1,1],[-3,2,1,0,3,4]]]
        self.assertEqual(journal.geometry(nx,uf,part),
                         dict(solid_count=2, units="in", bounds=[-3,0,0,1,3,4]))


class Copy(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        runner = self.root / "NXBIN/run_journal.exe"
        runner.parent.mkdir()
        runner.write_bytes(b"simulated runner")
        self.source = self.root / "中文 零件.prt"
        self.source.write_bytes(b"input")
        self.enterContext(patch.object(bg,"load_enum",return_value="1,0,2,3,4"))
        self.run = self.enterContext(patch.object(subprocess,"run"))

    def fake(self, argv, cwd, **options):
        self.assertNotIn(str(self.source), argv)
        self.assertEqual((cwd/"input.prt").read_bytes(),b"input")
        (cwd/"result.json").write_text(json.dumps(dict(
            solid_count=1, units="mm", bounds=[0,0,0,4,5,6])))

    def test_copy_only(self):
        self.run.side_effect = self.fake
        result = bg.measure(self.root,self.source)
        self.assertEqual(result["bounds"],[0,0,0,4,5,6])
        self.assertEqual(self.source.read_bytes(),b"input")
        self.run.assert_called_once()

    def test_changing_source(self):
        def change(argv, cwd, **options):
            self.fake(argv,cwd)
            self.source.write_bytes(b"changed")
        self.run.side_effect = change
        with self.assertRaises(ValueError):
            bg.measure(self.root,self.source)
        self.run.assert_called_once()

    def test_timeout(self):
        self.run.side_effect = subprocess.TimeoutExpired("runner",120)
        with self.assertRaisesRegex(ValueError,"timeout_no_retry"):
            bg.measure(self.root,self.source)
        self.run.assert_called_once()

    def test_non_part(self):
        with self.assertRaises(ValueError):
            bg.measure(self.root,self.root/"not-a-part.txt")
        self.run.assert_not_called()


if __name__ == "__main__":
    unittest.main()
