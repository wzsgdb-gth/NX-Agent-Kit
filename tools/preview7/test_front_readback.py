import json
import math
from pathlib import Path
import sys
from types import SimpleNamespace as Obj
import unittest
from tempfile import TemporaryDirectory

sys.path.insert(0, str(Path(__file__).resolve().parent))
import front_readback as journal
import front_sequence as seq
from test_shape_checks import fixture


def frames(case):
    rows = []
    for i, stage in enumerate(seq.STEPS[case]):
        row = dict(protocol="nxak.front-readback/1", stage=stage, tick=i, part="42",
                   pid=7, solids=int(stage != "no_bodies"), features=0)
        if row["solids"]:
            g, b = fixture("shaft" if case == "D" else "flange")
            if case == "E":
                order = [4, 0, 1, 3]
                g["cylinders"] = [g["cylinders"][j] for j in [2, 5] + order[:i]]
                b.update(faces=4+i, edges=4+2*i, volume_mm3=(13750-160*i)*math.pi,
                         area_mm2=(3850+48*i)*math.pi)
            row.update(geometry=g, body=b)
        rows.append(row)
    return rows


class Readback(unittest.TestCase):
    def test_steps(self):
        for case in seq.STEPS:
            report = seq.verify(case, frames(case))
            self.assertFalse(report["interactive_acceptance_verified"])

    def test_reject_mixed_evidence(self):
        for change in (dict(pid=8), dict(tick=0), dict(part="6"), dict(solids=True),
                       dict(features=1), dict(stage="shaft")):
            rows = frames("D")
            rows[1].update(change)
            with self.assertRaises(ValueError):
                seq.verify("D", rows)

    def test_hole_errors(self):
        for change in (dict(point=[0, 30, 0]), dict(radius=3.9),
                       dict(bounds=[26, -4, 1, 34, 4, 10]), dict(orientation=1)):
            rows = frames("E")
            rows[1]["geometry"]["cylinders"][2].update(change)
            with self.assertRaises(ValueError):
                seq.verify("E", rows)

    def test_missing(self):
        with self.assertRaises(ValueError):
            seq.verify("E", frames("E")[1:])

    def test_no_body_capture(self):
        p = Obj(Tag=4, PartUnits=1, ComponentAssembly=Obj(RootComponent=None), Features=[], Bodies=[])
        nx = Obj(BasePart=Obj(Units=Obj(Millimeters=1)), UF=Obj(UFSession=Obj(GetUFSession=lambda: None)))
        parts = Obj(Work=p, Display=p)
        self.assertEqual(journal.capture(nx, Obj(Parts=parts))["stage"], "no_bodies")
        for props in (dict(Tag=5), dict(PartUnits=2), dict(ComponentAssembly=Obj(RootComponent=1))):
            parts.Work = Obj(**{**vars(p), **props})
            with self.assertRaises(ValueError):
                journal.capture(nx, Obj(Parts=parts))

    def test_read(self):
        with TemporaryDirectory() as d:
            p = Path(d) / "frame.json"
            for bad in ('{"k":0,"k":1}', " "*65537):
                p.write_text(bad)
                with self.assertRaises(ValueError):
                    seq.read(p)
            p.write_text(json.dumps(frames("D")[0]))
            self.assertEqual(seq.read(p), frames("D")[0])
