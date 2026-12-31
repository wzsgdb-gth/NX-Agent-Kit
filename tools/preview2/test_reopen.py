"""Offline checks for the optional, metric single-solid inspection mode."""
import json
import math
from pathlib import Path
import subprocess
import sys
import tempfile
from types import SimpleNamespace as Obj
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import measure_background as bg
import measure_journal as journal


def sample():
    return dict(units="mm", solid_count=1, bounds=[-40,-40,0,40,40,10],
                volume_mm3=41186.28, face_count=8,
                cylinders=[[0, 0, 80, 0, 10, 1], [0, 0, 30, 0, 10, -1],
                           [30, 0, 8, 0, 10, -1], [0, 30, 8, 0, 10, -1],
                           [-30, 0, 8, 0, 10, -1], [0, -30, 8, 0, 10, -1]])


class Flange(unittest.TestCase):
    def setUp(self):
        self.nx = Obj(BasePart=Obj(Units=Obj(Millimeters=1, Inches=2)))
        self.nx.Face = Obj(FaceType=Obj(Planar=1, Cylindrical=2))
        self.rows = {}
        for tag, (x, y, d, low, high, sign) in enumerate(sample()["cylinders"]):
            r = d / 2
            self.rows[tag] = [16, [x, y, 5], [0, 0, sign], [x-r, y-r, low, x+r, y+r, high], r, 0, sign]
        self.faces = [Obj(Tag=i, SolidFaceType=2 if i < 6 else 1) for i in range(8)]
        self.mass = Mock(return_value=([0, 41.18628], []))
        self.uf = Obj(ModlGeneral=Obj(AskBoundingBox=lambda tag: sample()["bounds"]),
                      Modeling=Obj(AskMassProps3d=self.mass, AskFaceData=self.rows.__getitem__))
        self.body = Obj(IsSolidBody=True, Tag=12, GetFaces=lambda: self.faces)
        self.part = Obj(ComponentAssembly=Obj(RootComponent=None), PartUnits=1,
                        Bodies=[self.body])

    def inspect(self):
        return journal.geometry(self.nx,self.uf,self.part,flange=True)

    def test_metric_properties(self):
        ordinary = journal.geometry(self.nx,self.uf,self.part)
        self.assertEqual(set(ordinary), {"units","bounds","solid_count"})
        self.mass.assert_not_called()
        data = self.inspect()
        self.assertAlmostEqual(data.pop("volume_mm3"), sample()["volume_mm3"])
        self.assertEqual(data, dict(ordinary, face_count=8, cylinders=sample()["cylinders"]))
        self.mass.assert_called_once_with([12],1,1,3,1.0,1,[0.9999] + [0.0]*10)

    def test_invalid_faces(self):
        for field, value in [(1, [0, math.nan, 0]), (2, [1, 0, 0]), (2, [0, 0, 0]),
                             (2, [0, 0, math.inf]), (3, [0, 0, 2, 1, 1, 2]),
                             (4, -1), (4, math.nan), (6, 0), (6, True), (6, 1)]:
            row = self.rows[1].copy()
            row[field] = value
            with patch.dict(self.rows, {1: row}), self.assertRaises(ValueError):
                self.inspect()
        for kind in (1, 3):
            self.faces[1].SolidFaceType = kind
            with self.assertRaises(ValueError):
                self.inspect()

    def test_only_one_metric_solid(self):
        for units, bodies in [(2,[self.body]),(1,[]),(1,[self.body]*2),
                              (1,[Obj(IsSolidBody=False),self.body])]:
            self.part.PartUnits, self.part.Bodies = units, bodies
            with self.assertRaises(ValueError):
                self.inspect()
        self.mass.assert_not_called()

    def test_invalid_properties(self):
        for volume in (0, -1, float("nan"), float("inf")):
            self.mass.return_value = ([0, volume], [])
            with self.assertRaises(ValueError):
                self.inspect()


class Reopen(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        runner = self.root / "NXBIN/run_journal.exe"
        runner.parent.mkdir()
        runner.write_bytes(b"simulated runner")
        self.prt = self.root / "new.prt"
        self.prt.write_bytes(b"original")
        self.enterContext(patch.object(bg,"load_enum", return_value=""))
        self.run = self.enterContext(patch.object(subprocess,"run", side_effect=self.fake))
        self.data = sample()

    def fake(self, args, *, cwd, env, **kwargs):
        self.assertEqual(env["NXAK_MEASURE_MODE"],"flange")
        self.assertNotIn(str(self.prt), args)
        self.assertEqual((cwd/"input.prt").read_bytes(), b"original")
        (cwd/"result.json").write_text(json.dumps(self.data))

    def test_ugii_runner_command(self):
        (self.root / "NXBIN").rename(self.root / "UGII")
        self.assertEqual(bg.reopen(self.root, self.prt), sample())
        self.run.assert_called_once()
        self.assertEqual(self.run.call_args.args[0][0], str(self.root / "UGII/run_journal.exe"))

    def test_switch_while_staging_copy(self):
        (self.root / "NXBIN").rename(self.root / "UGII")

        def switch(root):
            (root / "NXBIN").mkdir()
            (root / "NXBIN/run_journal.exe").write_bytes(b"other")
            return ""

        with patch.object(bg, "load_enum", side_effect=switch), self.assertRaises(ValueError):
            bg.reopen(self.root, self.prt)
        self.run.assert_not_called()

    def test_runner_changed_while_measuring(self):
        def change(*args, **kwargs):
            self.fake(*args, **kwargs)
            (self.root / "NXBIN/run_journal.exe").write_bytes(b"changed")

        self.run.side_effect = change
        with self.assertRaises(ValueError):
            bg.reopen(self.root, self.prt)
        self.run.assert_called_once()

    def test_single_copy(self):
        self.assertEqual(bg.reopen(self.root,self.prt), sample())
        self.run.assert_called_once()
        self.assertEqual(self.prt.read_bytes(), b"original")

    def test_decline_bad_receipt(self):
        for change in (dict(units="in"),dict(solid_count=0,bounds=None),dict(solid_count=2),
                       dict(face_count=0),dict(face_count=True),dict(volume_mm3=True),
                       dict(volume_mm3=float("inf")),dict(extra=True),dict(bounds=[0]*6)):
            self.data = dict(sample(), **change)
            with self.assertRaises(ValueError):
                bg.reopen(self.root,self.prt)

    def test_full_size_receipt(self):
        rows = self.data["cylinders"][:2]
        for i in range(32):
            angle = math.pi * i / 16
            rows.append([30 * math.cos(angle), 30 * math.sin(angle), 3.125, 0.0, 10.0, -1])
        self.data.update(face_count=36, cylinders=rows)
        self.assertGreater(len(json.dumps(self.data)), 2048)
        self.assertEqual(bg.reopen(self.root, self.prt), self.data)
        rows.append(rows[-1])
        self.data["face_count"] += 1
        with self.assertRaises(ValueError):
            bg.reopen(self.root, self.prt)

    def test_required_cylinders(self):
        del self.data["cylinders"]
        with self.assertRaises(ValueError):
            bg.reopen(self.root, self.prt)
        for index, value in [(0, True), (1, math.inf), (2, 0), (3, 10), (4, math.nan),
                             (5, True), (5, -1.0), (5, 0), (5, 1)]:
            self.data = sample()
            self.data["cylinders"][1][index] = value
            with self.assertRaises(ValueError):
                bg.reopen(self.root, self.prt)
        for rows in ([], None, [None]*6, [[1]*5]*6):
            self.data = dict(sample(), cylinders=rows)
            with self.assertRaises(ValueError):
                bg.reopen(self.root, self.prt)

    def test_timeout_no_retry(self):
        self.run.side_effect = subprocess.TimeoutExpired("runner",120)
        with self.assertRaisesRegex(ValueError,"timeout_no_retry"):
            bg.reopen(self.root,self.prt)
        self.run.assert_called_once()


if __name__ == "__main__":
    unittest.main()
