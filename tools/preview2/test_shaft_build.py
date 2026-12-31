"""Offline shaft build, staged files, UF reopen and independent batch audit."""
import json
import math
import os
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace as Obj
import unittest
from unittest.mock import Mock, patch

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import batch_audit
import build
import build_journal
import measure_background
import measure_journal
import shaft_spec


class ShaftBuild(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.dict(os.environ, {
            "UGII_BASE_DIR": "other", "PYTHONPATH": "other", "NXAK_CHAMFER_PREVIEW": "old",
            "PATH": os.pathsep.join(["other/NXBIN", "other/UGII", "system"]),
        }))
        self.raw = (HERE / "shaft.json").read_bytes()
        self.params = json.loads(self.raw)["params"]
        self.base = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.root = self.base / "NX"
        runner = self.root / "NXBIN/run_journal.exe"
        runner.parent.mkdir(parents=True)
        runner.write_bytes(b"simulated only")
        self.out = self.base / "shaft"
        self.bounds = [0, -10, -10, 30, 10, 10]
        self.volume = 1720 * math.pi
        self.rows = [[0, 0, 12, 10, 30, 1], [0, 0, 20, 0, 10, 1]]
        self.run = self.enterContext(patch("subprocess.run", side_effect=self.worker))
        self.enterContext(patch.object(measure_background, "load_enum", return_value=""))

    def worker(self, command, *, cwd, env, **kwargs):
        self.assertEqual(env["UGII_BASE_DIR"], str(self.root))
        self.assertEqual(env["PATH"].split(os.pathsep), [str(self.root / "NXBIN"), "system"])
        self.assertNotIn("PYTHONPATH", env)
        self.assertNotIn("NXAK_CHAMFER_PREVIEW", env)
        self.assertEqual(Path(env["TEMP"]), cwd / "temp")
        if cwd == self.out:
            self.assertEqual(Path(command[1]).name, "build_journal.py")
            self.assertEqual((cwd / "shaft_spec.py").read_bytes(), (HERE / "shaft_spec.py").read_bytes())
            (cwd / "model.prt").write_bytes(b"simulated shaft")
            (cwd / "saved.json").write_text(json.dumps(dict(
                digest=env["NXAK_BUILD_DIGEST"], volume_mm3=self.volume)))
        else:
            self.assertEqual(Path(command[1]).name, "measure_journal.py")
            self.assertEqual(env["NXAK_MEASURE_MODE"], "shaft")
            self.assertEqual((cwd / "input.prt").read_bytes(), b"simulated shaft")
            result = dict(units="mm", solid_count=1, bounds=self.bounds,
                          volume_mm3=self.volume, face_count=5, cylinders=self.rows)
            (cwd / "result.json").write_text(json.dumps(result))

    def execute(self):
        result = build.build(self.raw, self.root, self.out, allow_write=True)
        self.assertEqual(self.run.call_count, 2)
        return result

    def test_staged_reopen_and_audit(self):
        result = self.execute()
        self.assertEqual(result["status"], "verified")
        self.assertEqual(result["measured"]["cylinders"], self.rows)
        batch_audit.verify_item(self.out, self.raw, result)
        # Reverse both segments. Total volume, bounds, axes and face count are unchanged.
        result["measured"]["cylinders"] = [[0, 0, 12, 0, 20, 1], [0, 0, 20, 20, 30, 1]]
        (self.out / "receipt.json").write_text(json.dumps(result))
        with self.assertRaises(ValueError):
            batch_audit.verify_item(self.out, self.raw, result)

    def test_wrong_shoulder_position(self):
        self.rows[0][3] += 1
        result = self.execute()
        self.assertEqual(result["status"], "uncertain")
        self.assertEqual(result["error"], "geometry_mismatch")

    def test_reopen_rejects_internal_wall(self):
        self.rows[0][5] = -1
        result = self.execute()
        self.assertEqual(result["status"], "uncertain")
        self.assertEqual(result["error"], "reopen_unconfirmed")

    def test_journal_unite_along_x(self):
        part = Obj(Bodies=[])
        def create(nx, target, kind, spec):
            self.assertEqual(kind, "cylinder")
            self.assertEqual(spec["dir"], [1, 0, 0])
            target.Bodies.append(Obj(IsSolidBody=True, Tag=len(target.Bodies)+1))

        def combine(nx, target, base, tool, operation):
            self.assertEqual(operation, "unite")
            self.assertIs(target.Bodies[0], base)
            self.assertIs(target.Bodies.pop(), tool)

        ops = Obj(create=Mock(side_effect=create), combine=Mock(side_effect=combine),
                  bodies=lambda p: {str(b.Tag): b for b in p.Bodies})
        sequence = shaft_spec.steps(self.params)
        build_journal.construct(None, part, ops, sequence, shaft=True)
        self.assertEqual(ops.create.call_count, 2)
        self.assertEqual(ops.create.call_args.args[-1]["origin"], [10, 0, 0])
        ops.combine.assert_called_once()
        part.Bodies.clear()
        sequence[-1]["op"] = "subtract"
        with self.assertRaises(ValueError):
            build_journal.construct(None, part, ops, sequence, shaft=True)

    def test_uf_absolute_cylinders(self):
        nx = Obj(BasePart=Obj(Units=Obj(Millimeters=1)), Face=Obj(FaceType=Obj(Planar=1, Cylindrical=2)))
        faces = [Obj(Tag=i, SolidFaceType=2 if i < 2 else 1) for i in range(5)]
        part = Obj(ComponentAssembly=Obj(RootComponent=None), PartUnits=1,
                   Bodies=[Obj(Tag=7, IsSolidBody=True, GetFaces=lambda: faces)])
        data = [[16, [20, 0, 0], [-1, 0, 0], [10, -6, -6, 30, 6, 6], 6, 0, 1],
                [16, [5, 0, 0], [1, 0, 0], [0, -10, -10, 10, 10, 10], 10, 0, 1]]
        uf = Obj(ModlGeneral=Obj(AskBoundingBox=lambda tag: self.bounds),
                 Modeling=Obj(AskMassProps3d=lambda *args: ([0, self.volume / 1000], []),
                              AskFaceData=data.__getitem__))
        actual = measure_journal.geometry(nx, uf, part, shaft=True)
        self.assertEqual(actual["cylinders"], self.rows)
        self.assertTrue(build.matches(actual, shaft_spec.expected(self.params), self.params, self.volume))
        for index, invalid in [(2, [0, 0, 1]), (6, -1), (6, True)]:
            data[0][index] = invalid
            with self.assertRaises(ValueError):
                measure_journal.geometry(nx, uf, part, shaft=True)
            data[0][index] = data[1][index]


if __name__ == "__main__":
    unittest.main()
