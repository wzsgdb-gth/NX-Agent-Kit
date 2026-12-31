import ast
import json
import math
import struct
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace as NS
from unittest import TestCase
from unittest.mock import Mock, patch

import production as pr
import solid_ops
import task_journal as tj
from production_tools import submit

TUBE = {"od": 20, "id": 10, "h": 40, "origin": [0, 0, 0], "dir": [0, 0, 1]}
SHAFT = {
    "segments": [{"d": 20, "l": 10}, {"d": 12, "l": 20}],
    "origin": [0, 0, 0],
    "dir": [1, 0, 0],
}
WHEEL = {
    "outer_d": 120,
    "bore": 30,
    "grooves": 3,
    "angle": 34,
    "depth": 8,
    "pitch": 19,
    "margin": 5,
    "origin": [0, 0, 0],
    "dir": [1, 0, 0],
}


def cube(size):
    points = [(x, y, z) for z in (0, size) for y in (0, size) for x in (0, size)]
    out = bytes(80) + struct.pack("<I", 12)
    for a, b, c, d in (
        (0, 2, 3, 1), (4, 5, 7, 6), (0, 1, 5, 4),
        (2, 6, 7, 3), (0, 4, 6, 2), (1, 3, 7, 5),
    ):
        for i, j in ((b, c), (c, d)):
            out += struct.pack("<12fH", 0, 0, 0, *points[a], *points[i], *points[j], 0)
    return out


STL = cube(10)
PDF = b"%PDF-1.7\nmock-data\n%%EOF\n"


def body(i, v):
    obj = Mock(Tag=i, vol=v, IsSolidBody=True)
    obj.GetFaces.return_value = [NS(Tag=i * 10)]
    obj.GetEdges.return_value = [Mock(Tag=i * 100), Mock(Tag=i * 100 + 1)]
    for e in obj.GetEdges():
        e.GetLength.return_value = 12.0
    return obj


class Manufacturing(TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        home = patch.object(Path, "home", return_value=Path(tmp.name).resolve())
        home.start()
        self.addCleanup(home.stop)
        self.session = Mock()
        self.nx = Mock()
        self.part = self.session.Parts.Work
        self.part.IsModified = False
        self.part.Tag = self.session.Parts.Display.Tag = 60
        self.part.PartUnits = self.nx.BasePart.Units.Millimeters
        self.part.Bodies = []
        self.part.DrawingSheets.CurrentDrawingSheet = NS(Tag=32, Name="PLATE")
        self.uf = self.nx.UF.UFSession.GetUFSession.return_value
        self.uf.ModlGeneral.AskBoundingBox.return_value = [
            0.0,
            0.0,
            0.0,
            10.0,
            10.0,
            10.0,
        ]
        self.uf.Modeling.AskMassProps3d.side_effect = lambda keys, *_: (
            [
                6.0,
                next(obj.vol for obj in self.part.Bodies if obj.Tag == keys[0]) / 1000,
            ],
            [],
        )
        self.part.Curves.CreateLine.side_effect = lambda a, b: NS(Tag=100)

    def execute(self, approve=lambda _: True):
        return tj.run(self.nx, self.session, approve)

    def query(self, **args):
        return pr.read(solid_ops, self.nx, self.session, "query:" + json.dumps(args))

    def test_syntax(self):
        ast.parse(Path(pr.__file__).read_text(encoding="utf8"), feature_version=(3, 7))

    def test_profile_integrals(self):
        self.assertAlmostEqual(pr.profile("shaft", SHAFT)[1], 1720 * math.pi)
        self.assertAlmostEqual(pr.profile("tube", TUBE)[1], 3000 * math.pi)
        points, v = pr.profile("vpulley", WHEEL)
        self.assertEqual(len(points), 16)
        self.assertLess(v, math.pi * (60**2 - 15**2) * 67)
        self.assertGreater(v, math.pi * (52**2 - 15**2) * 67)

    def test_invalid_sections(self):
        for kind, data in [
            ("tube", dict(TUBE, id=20)),
            ("shaft", dict(SHAFT, segments=[])),
            ("vpulley", dict(WHEEL, pitch=2)),
            ("tube", dict(TUBE, dir=[0, 0, 0])),
            ("vpulley", dict(WHEEL, bore=110)),
        ]:
            with self.subTest(kind=kind), self.assertRaises(ValueError):
                submit(kind, data)
        self.assertFalse(tj.ticket().exists())

    def test_tube(self):
        self.uf.Modl.CreateRevolved.side_effect = lambda *_: self.part.Bodies.append(
            body(1, 3000 * math.pi)
        )
        key = submit("tube", TUBE)["task_id"]
        self.execute()
        self.assertEqual(tj.task_status(key)["state"], "completed")
        self.assertEqual(self.part.Curves.CreateLine.call_count, 4)
        self.part.Save.assert_not_called()

    def test_batch_success(self):
        self.uf.Modl.CreateRevolved.side_effect = lambda *_: self.part.Bodies.append(
            body(1, 1720 * math.pi)
        )
        b = self.part.Features.CreateSphereBuilder.return_value
        b.CommitFeature.side_effect = lambda: self.part.Bodies.append(
            body(2, 36 * math.pi)
        )
        result = submit(
            "batch",
            {
                "ops": [
                    {"op": "shaft", "params": SHAFT},
                    {"op": "sphere", "params": {"d": 6, "center": [0, 0, 0]}},
                ]
            },
        )
        self.assertEqual(len(result["expected_volumes_mm3"]), 2)
        self.execute()
        self.session.SetUndoMark.assert_called_once()
        self.session.UndoToMark.assert_not_called()

    def test_batch_failure(self):
        def append(*_):
            self.part.Bodies.append(body(len(self.part.Bodies) + 1, 1720 * math.pi))

        self.uf.Modl.CreateRevolved.side_effect = append
        key = submit(
            "batch",
            {
                "ops": [
                    {"op": "shaft", "params": SHAFT},
                    {"op": "tube", "params": TUBE},
                    {"op": "tube", "params": TUBE},
                ]
            },
        )["task_id"]
        with self.assertRaises(RuntimeError):
            self.execute()
        self.assertEqual(tj.task_status(key)["failed_item"], 2)
        self.assertEqual(self.uf.Modl.CreateRevolved.call_count, 2)
        self.session.UndoToMark.assert_called_once()

    def test_whitelist(self):
        for ops in (
            [],
            [{"op": "save", "params": {}}],
            [{"op": "batch", "params": {"ops": []}}],
            [{"op": "tube", "params": TUBE}] * 13,
        ):
            with self.assertRaises(ValueError):
                submit("batch", {"ops": ops})
        self.assertFalse(tj.ticket().exists())

    def test_selection(self):
        self.part.Bodies = [body(1, 1000)]
        args = {
            "op": "topology",
            "id": "1",
            "kind": "edge",
            "axis": "x",
            "position": 5,
            "length": 12,
            "tolerance": 0.01,
        }
        self.assertEqual(len(self.query(**args)["matches"]), 2)
        self.assertEqual(self.query(**dict(args, position=8))["matches"], [])

    def test_distances(self):
        self.part.Bodies = [body(1, 1000), body(2, 900)]
        self.uf.Modeling.AskMinimumDist.return_value = (
            0.0,
            [1.0, 2.0, 3.0],
            [1.0, 2.0, 3.0],
        )
        self.assertEqual(self.query(op="distance", a="1", b="2")["distance_mm"], 0)
        self.assertEqual(
            self.query(op="edges", a="1", indices=[0, 1])["distance_mm"], 0
        )
        with self.assertRaises(ValueError):
            self.query(op="edges", a="1", indices=[-1, 1])
        with self.assertRaises(ValueError):
            self.query(op="delete", a="1", b="2")

    def test_interference(self):
        self.part.Bodies = [body(1, 1000), body(2, 900)]
        tool = self.part.AnalysisManager.CreateSimpleInterferenceObject.return_value
        interface = self.nx.GeometricAnalysis.SimpleInterference
        enum = interface.Result
        palette = type("FaceMethods", (), {"InterferingFaces": 11, "InterferenceSolid": 22})
        interface.InterferenceMethod = palette
        for status, overlap, touch in [
            (enum.InterferenceExists, True, False),
            (enum.OnlyEdgesOrFacesInterfere, False, True),
            (enum.NoInterference, False, False),
        ]:
            tool.PerformCheck.return_value = status
            result = self.query(op="interference", a="1", b="2")
            self.assertEqual(
                (result["interferes"], result["contact_only"]), (overlap, touch)
            )
        tool.PerformCheck.return_value = "unknown"
        with self.assertRaises(ValueError):
            self.query(op="interference", a="1", b="2")
        self.assertEqual(tool.Destroy.call_count, 4)
        self.assertEqual(tool.InterferenceType, 11)
        interface.InterferenceMethod = type("Legacy", (), {"InterferenceFaces": 5})
        tool.PerformCheck.return_value = enum.NoInterference
        self.query(op="interference", a="1", b="2")
        self.assertEqual(tool.InterferenceType, 5)
        interface.InterferenceMethod = type("SolidOnly", (), {"InterferenceSolid": 22})
        with self.assertRaisesRegex(ValueError, "unavailable"):
            self.query(op="interference", a="1", b="2")
        self.assertEqual(tool.PerformCheck.call_count, 5)
        self.assertEqual(tool.Destroy.call_count, 6)
        self.assertEqual(tool.Reset.call_count, 5)
        interface.InterferenceMethod = palette
        tool.Destroy = None
        tool.PerformCheck.side_effect = RuntimeError("analysis failed")
        with self.assertRaisesRegex(RuntimeError, "analysis failed"):
            self.query(op="interference", a="1", b="2")
        self.assertEqual(tool.Reset.call_count, 6)

    def test_replaced_sheet_cannot_export(self):
        submit("pdf", {"sheet": "PLATE", "filename": "plate.pdf", "sheet_id": "31"})
        with self.assertRaisesRegex(ValueError, "current sheet changed"):
            self.execute()
        self.part.PlotManager.CreatePrintPdfbuilder.assert_not_called()

    def test_pdf(self):
        submit("pdf", {"sheet": "PLATE", "filename": "plate.pdf"})
        b = self.part.PlotManager.CreatePrintPdfbuilder.return_value
        b.Commit.side_effect = lambda: Path(b.Filename).write_bytes(PDF)
        self.execute()
        self.assertEqual((tj.workspace() / "plate.pdf").read_bytes(), PDF)
        b.SourceBuilder.SetSheets.assert_called_once_with(
            [self.part.DrawingSheets.CurrentDrawingSheet]
        )
        self.assertIs(b.Units, self.nx.PrintPDFBuilder.UnitsOption.Metric)
        self.assertIs(b.Size, self.nx.PrintPDFBuilder.SizeOption.FullScale)
        self.assertIs(b.OutputText, self.nx.PrintPDFBuilder.OutputTextOption.Text)
        self.assertIs(b.Append, False)
        b.Destroy.assert_called_once()

    def stl_setup(self, **kwargs):
        self.part.Bodies = [body(1, 1000)]
        stamp = solid_ops.inspect(self.nx, self.session, "nx_measure")["snapshot"]
        params = dict(filename="plate.stl", snapshot=stamp)
        params.update(kwargs)
        submit("stl", params)
        b = self.session.DexManager.CreateStlCreator.return_value
        b.ExportSelectionBlock.Add.return_value = True
        b.ExportSelectionBlock.GetArray.return_value = self.part.Bodies
        b.Commit.side_effect = lambda: Path(b.OutputFile).write_bytes(STL)
        return b

    def test_stl(self):
        b = self.stl_setup()
        self.execute()
        self.assertEqual((tj.workspace() / "plate.stl").read_bytes(), STL)
        b.ExportSelectionBlock.Add.assert_called_once_with(self.part.Bodies[0])
        b.Destroy.assert_called_once()
        self.assertIs(b.ProcessHoldFlag, True)

    def test_stl_unbound_native(self):
        self.part.Bodies = [body(1, 1000)]
        submit("stl", {"filename": "plate.stl"})
        b = self.session.DexManager.CreateStlCreator.return_value
        b.ExportSelectionBlock.GetArray.return_value = self.part.Bodies
        b.Commit.side_effect = lambda: Path(b.OutputFile).write_bytes(STL)
        self.execute()
        self.assertEqual((tj.workspace() / "plate.stl").read_bytes(), STL)

    def test_stl_wrong_snapshot(self):
        for stamp in (None, 5, "X" * 64, "a" * 63):
            with self.assertRaises(ValueError):
                submit("stl", {"filename": "plate.stl", "snapshot": stamp})
        self.stl_setup(snapshot="0" * 64)
        approve = Mock()
        with self.assertRaisesRegex(ValueError, "source changed"):
            self.execute(approve)
        approve.assert_not_called()

    def test_stl_review_drift(self):
        b = self.stl_setup()

        def mutate(_):
            self.part.Bodies[0].vol += 3
            return True

        with self.assertRaisesRegex(ValueError, "source changed"):
            self.execute(mutate)
        b.Commit.assert_not_called()

    def test_stl_selection(self):
        b = self.stl_setup()
        b.ExportSelectionBlock.GetArray.return_value = []
        with self.assertRaisesRegex(RuntimeError, "selection changed"):
            self.execute()
        b.Commit.assert_not_called()
        b.Destroy.assert_called_once()

    def test_stl_selection_failure(self):
        b = self.stl_setup()
        b.ExportSelectionBlock.Add.return_value = False
        with self.assertRaisesRegex(RuntimeError, "selection failed"):
            self.execute()
        b.Commit.assert_not_called()
        b.Destroy.assert_called_once()

    def test_stl_during_export(self):
        b = self.stl_setup()

        def drift():
            Path(b.OutputFile).write_bytes(STL)
            self.part.Tag = self.session.Parts.Display.Tag = 61

        b.Commit.side_effect = drift
        with self.assertRaisesRegex(ValueError, "source changed"):
            self.execute()
        self.assertFalse((tj.workspace() / "plate.stl").exists())
        self.session.UndoToMark.assert_called_once()

    def test_stl_missing_file(self):
        b = self.stl_setup()
        b.Commit.side_effect = None
        with self.assertRaisesRegex(ValueError, "export file"):
            self.execute()
        self.assertFalse((tj.workspace() / "plate.stl").exists())

    def test_stl_bad_geometry(self):
        b = self.stl_setup()
        b.Commit.side_effect = lambda: Path(b.OutputFile).write_bytes(cube(9))
        with self.assertRaisesRegex(ValueError, "volume"):
            self.execute()
        self.assertFalse((tj.workspace() / "plate.stl").exists())

    def test_stl_open_geometry(self):
        b = self.stl_setup()
        open_mesh = STL[:80] + struct.pack("<I", 11) + STL[84:-50]
        b.Commit.side_effect = lambda: Path(b.OutputFile).write_bytes(open_mesh)
        with self.assertRaisesRegex(ValueError, "closed"):
            self.execute()
        self.assertFalse((tj.workspace() / "plate.stl").exists())

    def test_bad_output(self):
        for kind, raw in (("pdf", PDF[:-6]), ("stl", STL[:-1]), ("stl", bytes(84))):
            path = Path.home() / ("bad." + kind)
            path.write_bytes(raw)
            with self.assertRaises(ValueError):
                pr.verify_file(path, kind)
        with self.assertRaises(ValueError):
            submit("pdf", {"filename": "../file.pdf", "sheet": "PLATE"})

    def test_no_overwrite(self):
        submit("pdf", {"sheet": "PLATE", "filename": "plate.pdf"})
        b = self.part.PlotManager.CreatePrintPdfbuilder.return_value
        dest = tj.workspace() / "plate.pdf"

        def conflict():
            dest.write_bytes(b"other")
            Path(b.Filename).write_bytes(PDF)

        b.Commit.side_effect = conflict
        with self.assertRaises(FileExistsError):
            self.execute()
        self.assertEqual(dest.read_bytes(), b"other")

    def test_notes(self):
        params = {"sheet": "PLATE", "x": 10, "y": 10, "lines": ["Ra 1.6 um"]}
        with self.assertRaises(ValueError):
            submit("note", dict(params, lines=["<field>"]))
        submit("roughness", params)
        self.execute()
        b = self.part.Annotations.CreateDraftingNoteBuilder.return_value
        self.part.Annotations.CreateDraftingNoteBuilder.assert_called_once_with(
            self.nx.Annotations.SimpleDraftingAid.Null
        )
        b.Origin.Origin.SetValue.assert_called_once_with(
            self.nx.DisplayableObject.Null, self.nx.View.Null, self.nx.Point3d.return_value
        )
        b.Text.TextBlock.SetText.assert_called_once_with(params["lines"])
        b.Destroy.assert_called_once()

    def test_switched_sheet(self):
        submit("title", {"sheet": "OLD", "x": 10, "y": 20, "lines": ["title"]})
        with self.assertRaises(ValueError):
            self.execute()
        self.session.SetUndoMark.assert_not_called()

    def test_tolerance(self):
        from production_tools import drawings

        registry = {}
        server = NS(tool=lambda: lambda f: registry.setdefault(f.__name__, f))
        drawings(server, lambda _: {"dimensions": [{"id": "1", "value": 10.1}]})
        check = registry["check_dimension_tolerance"]
        self.assertTrue(check("1", 10, -0.1, 0.1)["within_tolerance"])
        self.assertFalse(check("1", 10, -0.1, 0.05)["within_tolerance"])
        with self.assertRaises(ValueError):
            check("1", 10, 0.2, 0.1)

    def test_note_markup(self):
        with self.assertRaises(ValueError):
            submit("note", {"lines": ["<FIELD>"], "sheet": "PLATE", "x": 0, "y": 0})
        self.assertFalse(tj.ticket().exists())

    def script_menu(self):
        import scripts

        tools = {}
        scripts.register(NS(tool=lambda: lambda fn: tools.setdefault(fn.__name__, fn)))
        return tools

    def test_script_report(self):
        menu = self.script_menu()
        b = self.part.Features.CreateSphereBuilder.return_value
        b.CommitFeature.side_effect = lambda: self.part.Bodies.append(
            body(2, 36 * math.pi)
        )
        run = menu["nx_script_execute"]("sphere(d=6,center=[0,0,0])", "60")["run_id"]
        self.execute()
        result = menu["nx_script_report"](run)
        self.assertEqual(result["verified_steps"], 1)
        self.assertEqual(result["state"], "completed")
        b.CommitFeature.assert_called_once()

    def test_script_part_guard(self):
        menu = self.script_menu()
        menu["nx_exec"]("sphere(d=6,center=[0,0,0])", "61")
        with self.assertRaises(ValueError):
            self.execute()
        self.session.SetUndoMark.assert_not_called()

    def test_script_error(self):
        menu = self.script_menu()
        run = menu["nx_gui_script"]("sphere(d=6,center=[0,0,0])", "60")["run_id"]
        with self.assertRaises(RuntimeError):
            self.execute()
        self.assertEqual(menu["nx_script_report"](run)["failed_item"], 1)
        self.session.UndoToMark.assert_called_once()

    def delete_task(self):
        self.part.Notes = [Mock(Tag=5), Mock(Tag=6)]
        for note in self.part.Notes:
            note.GetText.return_value = ["note" + str(note.Tag)]
        self.session.UpdateManager.GetDeleteList.return_value = []
        self.session.UpdateManager.AddObjectsToDeleteList.return_value = 0
        data = pr.read(solid_ops, self.nx, self.session, "nx_list_annotations")
        submit(
            "delete_note", {"id": "5", "text": "note5", "snapshot": data["snapshot"]}
        )

    def test_delete_note(self):
        self.delete_task()
        first = self.part.Notes[0]

        def update(_):
            self.part.Notes.pop(0)
            return 0

        self.session.UpdateManager.DoUpdate.side_effect = update
        self.execute()
        self.session.UpdateManager.AddObjectsToDeleteList.assert_called_once_with(
            [first]
        )

    def test_changed_note(self):
        self.delete_task()
        self.part.Notes[0].GetText.return_value = ["changed"]
        with self.assertRaises(ValueError):
            self.execute()
        self.session.SetUndoMark.assert_not_called()

    def test_existing_deletions(self):
        self.delete_task()
        self.session.UpdateManager.GetDeleteList.return_value = [Mock()]
        with self.assertRaises(ValueError):
            self.execute()
        self.session.SetUndoMark.assert_not_called()

    def test_bad_deletion(self):
        self.delete_task()
        self.session.UpdateManager.DoUpdate.return_value = 0
        with self.assertRaises(RuntimeError):
            self.execute()
        self.session.UndoToMark.assert_called_once()
