"""Legacy Journal regression. Can also run directly under embedded CPython 3.5/3.6."""
import importlib.util
import json
import math
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch


def load_journal():
    path = Path(__file__).resolve().parents[1] / "background_journal.py"
    spec = importlib.util.spec_from_file_location("nxak774_test_journal", str(path))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class EmbeddedPython(unittest.TestCase):
    def test_legacy_recipe_gate(self):
        journal = load_journal()
        # Never simulate a newer parser than the running interpreter.
        for version in [(3, 5), (3, 6)]:
            if version > sys.version_info[:2]:
                continue
            with patch.object(sys, "version_info", version):
                shapes = journal.geometry()
            self.assertEqual(shapes.journal is None, version == (3, 5))
            for shape in ("native_edit", "compound", "array_plate") + (("plate", "shaft", "flange") if version == (3, 5) else ()):
                with self.assertRaisesRegex(ValueError, "supports only"):
                    shapes.recipe(dict(shape=shape, params={}))
            with self.assertRaises(ValueError):
                shapes.recipe(dict(shape="sphere", params={"d": -1}))
        with patch.object(sys, "version_info", (3, 4)):
            with self.assertRaisesRegex(RuntimeError, "requires Python"):
                journal.geometry()

    @unittest.skipIf(sys.version_info[:2] < (3, 6), "NX 12 uses Python 3.6")
    def test_nx12_composites_without_contextvars(self):
        with patch.object(sys, "version_info", (3, 6, 5)), patch.dict(sys.modules, {"contextvars": None}):
            shapes = load_journal().geometry()
            self.assertIsNone(shapes.journal.bound_installation)
            with self.assertRaisesRegex(RuntimeError, "external MCP host"):
                shapes.journal.stage({})
            for kind, params, volume in [
                ("tube", dict(od=40, id=24, h=30), 7680 * math.pi),
                ("flange", dict(od=80, id=30, h=10, pcd=60, hole_d=8, count=4), 13110 * math.pi),
                ("shaft", dict(segments=[dict(d=20, l=10), dict(d=12, l=20)]), 1720 * math.pi),
                ("plate", dict(l=80, w=50, h=8, holes=[[15, 20, 6], [60, 25, 8]]), 32000 - 200 * math.pi),
            ]:
                with self.subTest(kind=kind):
                    request = dict(shape=kind, params=params)
                    self.assertAlmostEqual(shapes.recipe(request)[2], volume)

    def test_primitive_journals(self):
        for request, builder, volume in [
            (dict(l=20, w=12, h=5), "BlockFeature", 1200),
            (dict(shape="sphere", params=dict(d=6)), "Sphere", 36 * math.pi),
            (dict(shape="cylinder", params=dict(d=6, h=8)), "Cylinder", 72 * math.pi),
            (dict(shape="cone", params=dict(d1=6, d2=2, h=9)), "Cone", 39 * math.pi),
        ]:
            with self.subTest(builder=builder), TemporaryDirectory() as folder:
                self.run_primitive(Path(folder).resolve(), request, builder, volume)

    def run_primitive(self, home, request, builder, volume):
        journal = load_journal()
        key = "a" * 32
        root = home / ".nxak-v2" / "jobs" / key
        root.mkdir(parents=True)
        (root / "request.json").write_text(json.dumps(request), encoding="utf8")
        nx, session = Mock(), Mock()
        session.Parts.Work = None
        part = Mock(Tag=15, Bodies=[], PartUnits=nx.BasePart.Units.Millimeters)
        part.Save.return_value.NumberUnsavedParts = 0

        def display(*args):
            session.Parts.Work = session.Parts.Display = part
            return part

        session.Parts.NewDisplay.side_effect = display
        body = Mock(Tag=42, IsSolidBody=True)
        body.GetEdges.return_value = body.GetFaces.return_value = []
        instance = getattr(part.Features, "Create" + builder + "Builder").return_value
        instance.CommitFeature.side_effect = lambda: part.Bodies.append(body)
        uf = nx.UF.UFSession.GetUFSession.return_value
        uf.ModlGeneral.AskBoundingBox.return_value = [0, 0, 0, 20, 20, 20]
        uf.Modeling.AskMassProps3d.return_value = [[1.0, volume / 1000]]
        with patch.dict(os.environ, NXAK_JOB_HOME=str(home), NXAK_REQUEST_DIGEST="wrong"):
            with self.assertRaisesRegex(ValueError, "request changed"):
                journal.build(nx, session, key)
            session.Parts.NewDisplay.assert_not_called()
            os.environ["NXAK_REQUEST_DIGEST"] = journal.geometry().digest(request)
            journal.build(nx, session, key)
        instance.CommitFeature.assert_called_once_with()
        instance.Destroy.assert_called_once_with()
        part.Save.return_value.Dispose.assert_called_once_with()
        receipt = json.loads((root / "saved.json").read_text(encoding="utf8"))
        self.assertEqual(receipt["request"], request)
        if "shape" in request:
            self.assertAlmostEqual(receipt["volume_mm3"], volume)


if __name__ == "__main__":
    unittest.main()
