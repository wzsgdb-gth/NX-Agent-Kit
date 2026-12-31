"""Offline checks for the batch-only expression verification Journal."""
import ast
from contextlib import contextmanager
import importlib.util
import math
from pathlib import Path
import tempfile
from types import SimpleNamespace as NS
import unittest
from unittest.mock import Mock

spec = importlib.util.spec_from_file_location("verify_native702", Path(__file__).with_name("verify_native702.py"))
journal = importlib.util.module_from_spec(spec)
spec.loader.exec_module(journal)


@contextmanager
def sample(target):
    with tempfile.TemporaryDirectory() as where:
        root = Path(where).resolve()
        path = root / "copy.prt"
        path.write_bytes(b"fixture")
        nx = NS(BasePart=NS(Units=NS(Millimeters=1), SaveComponents=NS(FalseValue=False),
                            CloseAfterSave=NS(FalseValue=False)), Face=NS(FaceType=NS(Cylindrical=2)),
                Session=NS(MarkVisibility=NS(Invisible=0)))
        part = NS(FullPath=str(path), ComponentAssembly=NS(RootComponent=None), PartUnits=1)
        body = NS(Tag=33, IsSolidBody=True)
        part.Bodies = [body]
        expressions = {k: NS(Name=k, NumberValue=v, RightHandSide=str(v)) for k, v in target.items()}
        shaft = "nxak_mid" in target
        if shaft:
            expressions["nxak_mid"].RightHandSide = "nxak_l1 + nxak_l2"
            expressions["nxak_height"].RightHandSide = "nxak_mid + nxak_l3"
        else:
            expressions["nxak_height"].RightHandSide = "nxak_plate + nxak_rise"
        part.Expressions = list(expressions.values())
        parts = NS(Work=None, Display=None)
        session = NS(Parts=parts, SetUndoMark=Mock(return_value=3), UpdateManager=NS())
        uf = NS(Modeling=NS(), ModlGeneral=NS())

        def geometry(values):
            height, bore = values["nxak_height"], values["nxak_bore"]
            if shaft:
                od, mid, depth = 64, values["nxak_mid"], values["nxak_depth"]
                cylinders = [(32, 0, 12, 1), (24, 12, mid, 1), (values["nxak_d3"]/2, mid, height, 1),
                             (13, 0, depth, -1), (bore/2, depth, height, -1)]
            else:
                od, plate = values["nxak_od"], values["nxak_plate"]
                cylinders = [(od/2, 0, plate, 1), (24, plate, height, 1),
                             (bore/2, 0, plate, -1), (bore/2, plate, height, -1)]
            boxes = {33: [-od/2, -od/2, 0, od/2, od/2, height]}
            for i, (r, lo, hi, _) in enumerate(cylinders):
                boxes[i] = [-r, -r, lo, r, r, hi]
            body.GetFaces = lambda: [NS(Tag=i, SolidFaceType=2) for i in range(len(cylinders))]
            uf.ModlGeneral.AskBoundingBox = boxes.__getitem__
            uf.Modeling.AskFaceData = lambda i: (0, (0, 0, 0), (0, 0, 1), 0,
                                                  cylinders[i][0], 0, cylinders[i][-1])
            volume = sum(math.pi*r*r*(hi-lo)*sign for r, lo, hi, sign in cylinders)
            uf.Modeling.AskMassProps3d = lambda *_: ([0, volume/1000],)

        def update(_):
            for k, e in expressions.items():
                if k not in ("nxak_height", "nxak_mid"):
                    e.NumberValue = float(e.RightHandSide)
            if shaft:
                expressions["nxak_mid"].NumberValue = 12 + expressions["nxak_l2"].NumberValue
                expressions["nxak_height"].NumberValue = expressions["nxak_mid"].NumberValue + 40
            else:
                expressions["nxak_height"].NumberValue = expressions["nxak_plate"].NumberValue + 16
            geometry({k: e.NumberValue for k, e in expressions.items()})
            return 0

        def open_copy(_):
            parts.Work = parts.Display = part
            return part, NS(NumberUnloadedParts=0, Dispose=Mock())

        geometry(target)
        session.UpdateManager.DoUpdate = Mock(side_effect=update)
        parts.OpenDisplay = Mock(side_effect=open_copy)
        part.Save = Mock(return_value=NS(NumberUnsavedParts=0, Dispose=Mock()))
        yield nx, session, uf, path, part


class VerifyNative(unittest.TestCase):
    def test_compatible_and_pinned(self):
        ast.parse(Path(journal.__file__).read_bytes(), feature_version=(3, 7))
        with sample(journal.BASE) as (_, _, _, path, _):
            journal.isolated(path.parent)
            journal.private_copy(path, journal.digest(path))
            with self.assertRaises(ValueError):
                journal.private_copy(path, "0"*64)

    def test_edit_and_verify_are_separate(self):
        with sample(journal.BASE) as (nx, session, uf, path, part):
            report = journal.run(nx, session, uf, path, "edit")
            self.assertEqual(report["before"]["values"], journal.BASE)
            self.assertEqual(report["after"]["values"], journal.CHANGED)
            self.assertNotEqual(report["before"]["volume_mm3"], report["after"]["volume_mm3"])
            session.UpdateManager.DoUpdate.assert_called_once_with(3)
            part.Save.assert_called_once_with(False, False)
            part.Save.return_value.Dispose.assert_called_once()
        with sample(journal.CHANGED) as (nx, session, uf, path, part):
            self.assertEqual(journal.run(nx, session, uf, path, "verify")["reopened"], report["after"])
            part.Save.assert_not_called()
            session.UpdateManager.DoUpdate.assert_not_called()

    def test_shaft_recomputes_two_heights_and_recess(self):
        with sample(journal.SHAFT) as (nx, session, uf, path, part):
            report = journal.run(nx, session, uf, path, "edit", "native_shaft")
            self.assertEqual(report["before"]["values"], journal.SHAFT)
            after = report["after"]
            self.assertEqual(after["values"], journal.SHAFT_CHANGED)
            self.assertEqual(after["bounds_mm"], [-32, -32, 0, 32, 32, 88])
            self.assertIn([26, 0, 8, -1], after["cylinders"])
            self.assertIn([18, 8, 88, -1], after["cylinders"])
            self.assertAlmostEqual(after["volume_mm3"], math.pi/4 *
                                   (64**2*12 + 48**2*36 + 36**2*40 - 18**2*80 - 26**2*8))
            part.Save.assert_called_once_with(False, False)
        with sample(journal.SHAFT_CHANGED) as (nx, session, uf, path, part):
            self.assertEqual(journal.run(nx, session, uf, path, "verify", "native_shaft")["reopened"], after)
            part.Save.assert_not_called()

    def test_shaft_wrong_dependency_and_kind(self):
        with sample(journal.SHAFT) as (nx, session, uf, path, part):
            with self.assertRaises(ValueError):
                journal.run(nx, session, uf, path, "edit", "shaft")
            session.Parts.OpenDisplay.assert_not_called()
            next(e for e in part.Expressions if e.Name == "nxak_mid").RightHandSide = "40"
            with self.assertRaisesRegex(ValueError, "missing shaft dependency"):
                journal.run(nx, session, uf, path, "edit", "native_shaft")
            part.Save.assert_not_called()

    def test_stale_geometry_or_bad_formula_never_saves(self):
        for error in ("stale", "formula", "update", "bore", "wrong_session"):
            with self.subTest(error=error), sample(journal.BASE) as (nx, session, uf, path, part):
                if error == "stale":
                    session.UpdateManager.DoUpdate = Mock(return_value=0)
                elif error == "formula":
                    part.Expressions[-1].RightHandSide = "28"
                elif error == "update":
                    session.UpdateManager.DoUpdate = Mock(return_value=1)
                elif error == "bore":
                    part.Bodies[0].GetFaces = lambda: [NS(Tag=i, SolidFaceType=2) for i in (0, 1, 3)]
                else:
                    session.Parts.Work = part
                with self.assertRaises((ValueError, RuntimeError)):
                    journal.run(nx, session, uf, path, "edit")
                part.Save.assert_not_called()
