import ast
import hashlib
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace as NS
from unittest import TestCase
from unittest.mock import MagicMock, Mock, patch

import solid_ops as ops
import task_journal as tj
import workshop as w

STEP = b"ISO-10303-21;\nHEADER;\nENDSEC;\nDATA;\nENDSEC;\nEND-ISO-10303-21;\n"


def mockbody(key, volume=120000):
    body = Mock(Tag=key, vol=volume, IsSolidBody=True, IsSheetBody=False, Color=3)
    face = Mock(Tag=key * 100, Color=3, SolidFaceType="Planar")
    face.GetEdges.return_value = []
    body.GetFaces.return_value = [face]
    body.GetEdges.return_value = [Mock(Tag=key * 10 + i) for i in range(2)]
    return body


class Workshop(TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        home = patch.object(Path, "home", return_value=Path(tmp.name).resolve())
        home.start()
        self.addCleanup(home.stop)
        tj.workspace().mkdir(parents=True)
        self.session = Mock()
        self.nx = Mock()
        self.part = self.session.Parts.Work
        self.part.Tag = self.session.Parts.Display.Tag = 3
        self.part.PartUnits = self.nx.BasePart.Units.Millimeters
        self.body = mockbody(1)
        self.part.Bodies = [self.body]
        self.uf = self.nx.UF.UFSession.GetUFSession.return_value
        self.uf.ModlGeneral.AskBoundingBox.return_value = [
            0.0,
            0.0,
            0.0,
            100.0,
            60.0,
            20.0,
        ]
        self.uf.Modeling.AskMassProps3d.side_effect = lambda tags, *_: (
            [184.0, self.body.vol / 1000],
            [],
        )
        self.expr = NS(Name="p1", RightHandSide="30")
        self.feature = Mock(Tag=8)
        self.feature.GetExpressions.return_value = [
            self.expr,
            NS(Name="p2", RightHandSide="p1*2"),
        ]
        self.part.Features = MagicMock()
        self.part.Features.__iter__.return_value = [self.feature]
        self.session.UpdateManager.DoUpdate.return_value = 0
        self.snapshot = ops.inspect(self.nx, self.session, "nx_measure")["snapshot"]
        self.view = NS(Tag=81, Name="Top")
        self.part.DrawingSheets = MagicMock()
        self.part.DrawingSheets.CurrentDrawingSheet.GetDraftingViews.return_value = [
            self.view
        ]
        self.part.Dimensions = MagicMock()
        self.dims = []
        self.part.Dimensions.__iter__.return_value = self.dims

    def stage(self, k, p, state=None):
        return tj.stage({"op": "workshop", "kind": k, "params": p, "snapshot": state})[
            "task_id"
        ]

    def execute(self, approve=lambda _: True):
        return tj.run(self.nx, self.session, approve)

    def read(self, name):
        return w.read(ops, self.nx, self.session, name)

    def test_syntax(self):
        ast.parse(Path(w.__file__).read_text(encoding="utf8"), feature_version=(3, 7))

    def test_bad_shapes(self):
        for kind, p in [
            ("shell", {"target": "1", "index": -1, "thickness": 1}),
            ("helix", {"pitch": 0, "diameter": 10, "turns": 2}),
            (
                "loft",
                {"profiles": [{"x": 0, "y": 1, "z": 0, "r": 1}] * 2, "body": "solid"},
            ),
            ("param", {"target": "8", "values": {"p1": "exec()"}}),
            ("color", {"target": "1", "color": 217}),
        ]:
            with self.subTest(k=kind), self.assertRaises(ValueError):
                self.stage(kind, p, self.snapshot if "target" in p else None)
        self.assertFalse(tj.ticket().exists())

    def prepare_cut(self, kind):
        p = {
            "target": "1",
            "x": 15,
            "y": 15,
            "bore": 8,
            "outer": 16,
            "depth": 22,
            "offset": 0,
        }
        p.update({"recess": 4} if kind == "counterbore" else {"angle": 90})
        self.assertAlmostEqual(w.recess(p), 4)
        for builder in (
            self.part.Features.CreateConeBuilder.return_value,
            self.part.Features.CreateCylinderBuilder.return_value,
        ):
            builder.CommitFeature.side_effect = lambda: self.part.Bodies.append(
                mockbody(2)
            )

        def subtract():
            self.part.Bodies.pop()
            self.body.vol -= 100

        b = self.part.Features.CreateBooleanBuilderUsingCollector.return_value
        b.CommitFeature.side_effect = subtract
        self.stage(kind, p, self.snapshot)
        return b

    def test_recesses(self):
        for kind in ("counterbore", "countersink"):
            with self.subTest(kind=kind):
                self.body.vol = 120000
                b = self.prepare_cut(kind)
                self.execute()
                self.assertEqual(self.body.vol, 119800)
                self.assertGreaterEqual(b.Destroy.call_count, 2)

    def test_second_cut_rollback(self):
        b = self.prepare_cut("countersink")
        original = b.CommitFeature.side_effect

        def fail_second():
            if self.body.vol < 120000:
                raise RuntimeError("cut failed")
            original()

        b.CommitFeature.side_effect = fail_second
        with self.assertRaises(RuntimeError):
            self.execute()
        self.session.UndoToMark.assert_called_once()
        self.assertEqual(b.Destroy.call_count, 2)

    def test_surface(self):
        self.stage("shell", {"target": "1", "index": 0, "thickness": 2}, self.snapshot)
        with self.assertRaisesRegex(ValueError, "axis-aligned box"):
            self.execute()
        self.part.Features.CreateShellBuilder.assert_not_called()

    def test_loft_and_thicken(self):
        sheet = mockbody(4)
        sheet.IsSolidBody = False
        sheet.IsSheetBody = True
        self.stage(
            "loft",
            {
                "profiles": [{"x": 0, "y": 0, "z": z, "r": 10 + z} for z in (0, 5)],
                "body": "sheet",
            },
        )
        b = self.part.Features.CreateThroughCurvesBuilder.return_value
        b.CommitFeature.side_effect = lambda: self.part.Bodies.append(sheet)
        self.execute()
        self.assertEqual(b.SectionsList.Append.call_count, 2)
        info = self.read("nx_sheet_bodies")
        self.assertEqual(info["sheets"][0]["id"], "4")
        self.stage(
            "thicken",
            {"target": "4", "thickness": 1.5, "reverse": True},
            info["snapshot"],
        )
        b = self.part.Features.CreateThickenBuilder.return_value
        b.CommitFeature.side_effect = lambda: self.part.Bodies.append(mockbody(5))
        self.execute()
        self.assertTrue(b.ReverseDirection)
        b.Destroy.assert_called_once()

    def test_helix(self):
        self.stage("helix", {"pitch": 3, "diameter": 10, "turns": 2.5})
        self.execute()
        self.assertEqual(
            self.part.Features.CreateHelixBuilder.return_value.NumberOfTurns, "2.5"
        )

    def test_feature_edit(self):
        p = self.read("nx_params:8")
        self.assertFalse(p["values"][1]["editable"])
        self.stage("param", {"target": "8", "values": {"p1": 44}}, p["snapshot"])
        self.execute()
        self.assertEqual(self.expr.RightHandSide, "44")
        self.session.UpdateManager.DoUpdate.assert_called_once()

    def test_feature_protection(self):
        p = self.read("nx_params:8")
        for name in ("p2", "p1"):
            self.stage("param", {"target": "8", "values": {name: 16}}, p["snapshot"])
            if name == "p1":
                self.expr.RightHandSide = "31"
            with self.assertRaises(ValueError):
                self.execute()
        self.session.SetUndoMark.assert_not_called()

    def test_palette(self):
        style = self.session.DisplayManager.NewDisplayModification.return_value
        style.Apply.side_effect = lambda selected: setattr(
            selected[0], "Color", style.NewColor
        )
        info = self.read("nx_list_faces:1")
        self.assertEqual(info["faces"][0]["tag"], "100")
        self.stage(
            "face_color",
            {"target": "1", "faces": ["100"], "color": 9},
            info["snapshot"],
        )
        self.execute()
        self.assertEqual(self.body.GetFaces()[0].Color, 9)
        style.Dispose.assert_called_once()

    def test_body_palette_checks_every_face(self):
        style = self.session.DisplayManager.NewDisplayModification.return_value
        style.Apply.side_effect = lambda selected: setattr(selected[0], "Color", 9)
        self.stage("color", {"target":"1", "color":9}, self.snapshot)
        with self.assertRaisesRegex(RuntimeError, "colour readback"):
            self.execute()
        self.session.UndoToMark.assert_called_once()
        style.Dispose.assert_called_once()

    def test_face_palette_preserves_body_color(self):
        style = self.session.DisplayManager.NewDisplayModification.return_value
        def wrong_scope(selected):
            selected[0].Color = self.body.Color = 9
        style.Apply.side_effect = wrong_scope
        self.stage("face_color", {"target":"1", "faces":["100"], "color":9}, self.snapshot)
        with self.assertRaisesRegex(RuntimeError, "body colour"):
            self.execute()
        self.session.UndoToMark.assert_called_once()

    def test_apply_all_face_colors(self):
        style = self.session.DisplayManager.NewDisplayModification.return_value
        def correct(selected):
            self.assertTrue(style.ApplyToAllFaces)
            selected[0].Color = selected[0].GetFaces()[0].Color = style.NewColor
        style.Apply.side_effect = correct
        self.stage("color", {"target":"1", "color":9}, self.snapshot)
        self.execute()
        self.session.UndoToMark.assert_not_called()

    def test_view_cancel(self):
        key = self.stage("view", {"orient": "iso"})
        self.assertFalse(self.execute(lambda _: False))
        self.assertEqual(tj.task_status(key)["state"], "cancelled")
        self.part.ModelingViews.WorkView.Orient.assert_not_called()

    def test_modification_api_variants(self):
        uf = self.nx.UF.UFSession.GetUFSession.return_value
        part = NS(Tag=17)
        for state in (False, True, 0, 1):
            uf.Part.IsModified.return_value = state
            self.assertIs(w.is_modified(self.nx, part), bool(state))
            uf.Part.IsModified.assert_called_with(17)
        for unknown in (None, -1, 2, "", 0.0):
            uf.Part.IsModified.return_value = unknown
            with self.assertRaises(ValueError):
                w.is_modified(self.nx, part)
        uf.Part.IsModified.reset_mock()
        self.assertIs(w.is_modified(self.nx, NS(IsModified=True)), True)
        uf.Part.IsModified.assert_not_called()

    def test_step_path(self):
        for path in (
            "../demo.stp",
            "NUL.step",
            "demo.x_t",
            "\\sub\\a.step",
            "a.step:stream",
        ):
            with self.assertRaises(ValueError):
                w.step_path(path)

    def export(self):
        self.part.IsModified = False
        source = tj.part_path("demo.prt")
        source.touch()
        self.part.FullPath = str(source)
        b = self.session.DexManager.CreateStepCreator.return_value
        b.Commit.side_effect = lambda: Path(b.OutputFile).write_bytes(STEP)
        self.stage("export_step", {"path": "demo.step"}, self.snapshot)
        return w.step_path("demo.step"), b

    def test_export(self):
        path, b = self.export()
        self.execute()
        self.assertEqual(path.read_bytes(), STEP)
        self.assertIs(b.FileSaveFlag, False)
        b.Destroy.assert_called_once()

    def test_no_overwrite(self):
        path, b = self.export()

        def race():
            path.write_bytes(b"existing")
            Path(b.OutputFile).write_bytes(STEP)

        b.Commit.side_effect = race
        with self.assertRaises(FileExistsError):
            self.execute()
        self.assertEqual(path.read_bytes(), b"existing")

    def test_invalid_export(self):
        path, b = self.export()
        b.Commit.side_effect = lambda: Path(b.OutputFile).write_bytes(b"truncated")
        with patch("time.monotonic", side_effect=[0, 1, 6]), patch("time.sleep"), self.assertRaises(ValueError):
            self.execute()
        b.Commit.assert_called_once()
        self.assertFalse(path.exists())

    def test_step_envelope(self):
        path = w.step_path("demo.step")
        for bad in (
            STEP.replace(b"HEADER;", b""), STEP.replace(b"DATA;", b"/* DATA; */"),
            STEP.replace(b"HEADER;", b"DATA;"), STEP.replace(b"ENDSEC;", b"", 1),
            STEP.replace(b"ENDSEC;\nEND-", b"/*ENDSEC;*/\nEND-"),
            STEP.replace(b"DATA;", b"'DATA;';"), STEP + b"HEADER;",
            STEP.replace(b"DATA;", b"DATA;\n#1='no end;"), STEP + b"/*",
            STEP.replace(b"DATA;", b"DATA;\n#1=\"binary;"),
        ):
            path.write_bytes(bad)
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                w.step_digest(path)
        valid = STEP.replace(b"HEADER;", b"HEADER; FILE_NAME('a;''DATA;ENDSEC;');")
        valid += b" /* trailing */"
        path.write_bytes(valid)
        self.assertEqual(w.step_digest(path), hashlib.sha256(valid).hexdigest())
        w._step_envelope(valid[i:i+1] for i in range(len(valid)))

    def test_stability_restarts_after_rewrite(self):
        path, b = self.export()
        first = STEP.replace(b"DATA;", b"DATA;#1=A();")
        final = first.replace(b"A()", b"B()")
        b.Commit.side_effect = lambda: Path(b.OutputFile).write_bytes(first)
        calls = []

        def progress(_):
            calls.append(1)
            if len(calls) == 1:
                scratch = Path(b.OutputFile)
                stamp = scratch.stat()
                scratch.write_bytes(final)
                os.utime(str(scratch), ns=(stamp.st_atime_ns, stamp.st_mtime_ns))

        with patch("time.sleep", side_effect=progress):
            self.execute()
        self.assertEqual(len(calls), 2)
        self.assertEqual(path.read_bytes(), final)
        b.Commit.assert_called_once()

    def test_late_completion(self):
        path, b = self.export()
        b.Commit.side_effect = lambda: Path(b.OutputFile).write_bytes(STEP[:14])
        samples = iter((STEP, None))

        def progress(_):
            data = next(samples)
            if data:
                Path(b.OutputFile).write_bytes(data)

        with patch("time.sleep", side_effect=progress):
            self.execute()
        self.assertEqual(path.read_bytes(), STEP)
        b.Commit.assert_called_once()

    def test_source_rewrite_during_review(self):
        path, b = self.export()
        source = Path(self.part.FullPath)
        source.write_bytes(b"one")

        def change(_):
            stamp = source.stat()
            source.write_bytes(b"two")
            os.utime(str(source), ns=(stamp.st_atime_ns, stamp.st_mtime_ns))
            return True

        with self.assertRaises(RuntimeError):
            self.execute(change)
        b.Commit.assert_not_called()
        self.assertFalse(path.exists())

    def test_source_rewrite_during_export(self):
        path, b = self.export()

        def change():
            Path(b.OutputFile).write_bytes(STEP)
            Path(self.part.FullPath).write_bytes(b"changed")

        b.Commit.side_effect = change
        with patch("time.sleep"), self.assertRaises(ValueError):
            self.execute()
        self.assertFalse(path.exists())
        b.Commit.assert_called_once()

    def test_part_switched_during_export(self):
        path, b = self.export()

        def change():
            Path(b.OutputFile).write_bytes(STEP)
            self.part.FullPath = str(tj.part_path("other.prt"))
            Path(self.part.FullPath).touch()

        b.Commit.side_effect = change
        with patch("time.sleep"), self.assertRaises(ValueError):
            self.execute()
        self.assertFalse(path.exists())
        b.Commit.assert_called_once()

    def bound_import(self, name="new.prt", save=True):
        path = w.step_path("source.step")
        path.write_bytes(STEP)
        self.part.Bodies = []
        self.part.FullPath = str(tj.part_path(name))
        self.part.ComponentAssembly.RootComponent = None
        job = dict(op="workshop", kind="import_bound", snapshot=None,
                   params=dict(path=path.name, digest=w.step_digest(path),
                               fit=True, save_to=name if save else None))
        target = dict(name=name, id=tj.work_id(self.session),
                      binding=tj.file_binding(dict(op="save", path=name)))
        self.enterContext(patch.object(tj, "verify_installation"))
        installation = tj.bound_installation.set("a" * 64)
        work = tj.bound_work.set(target)
        try:
            return tj.stage(job, track_file=save)["task_id"]
        finally:
            tj.bound_work.reset(work)
            tj.bound_installation.reset(installation)

    def test_bound_import_no_save(self):
        self.bound_import(save=False)
        builder = self.session.DexManager.CreateStepImporter.return_value
        builder.Commit.side_effect = lambda: self.part.Bodies.append(self.body)
        self.execute()
        self.part.ModelingViews.WorkView.Fit.assert_called_once()
        self.part.Save.assert_not_called()

    def test_import_save_failure_records_partial_result(self):
        key = self.bound_import()
        builder = self.session.DexManager.CreateStepImporter.return_value
        builder.Commit.side_effect = lambda: self.part.Bodies.append(self.body)
        self.part.Save.return_value.NumberUnsavedParts = 1
        with self.assertRaisesRegex(RuntimeError, "save failed"):
            self.execute()
        self.assertEqual(tj.task_status(key), dict(task_id=key, state="failed",
                                                 import_completed=True, manual_review=True))
        self.part.Save.assert_called_once()
        self.session.UndoToMark.assert_not_called()

    def test_import_save_raced_destination(self):
        key = self.bound_import()
        def create_file():
            self.part.Bodies.append(self.body)
            tj.part_path("new.prt").write_bytes(b"other")
        self.session.DexManager.CreateStepImporter.return_value.Commit.side_effect = create_file
        with self.assertRaises(ValueError):
            self.execute()
        self.assertTrue(tj.task_status(key)["import_completed"])
        self.part.Save.assert_not_called()
        self.assertEqual(tj.part_path("new.prt").read_bytes(), b"other")

    def test_step_import(self):
        path = w.step_path("demo.step")
        path.write_bytes(STEP)
        self.part.Bodies = []
        self.stage("import_step", {"path": path.name, "digest": w.step_digest(path)})
        b = self.session.DexManager.CreateStepImporter.return_value
        b.Commit.side_effect = lambda: self.part.Bodies.append(self.body)
        self.execute()
        b.Destroy.assert_called_once()
        self.part.Save.assert_not_called()

        self.session.DexManager.CreateStep214Importer.assert_not_called()

    def legacy_fixture(self):
        del self.session.DexManager.CreateStepImporter
        self.part.Bodies = []
        settings = Path.home() / "STEP214UG" / "step214ug.def"
        settings.parent.mkdir()
        settings.touch()
        env = patch.dict(os.environ, UGII_BASE_DIR=str(Path.home()))
        env.start()
        self.addCleanup(env.stop)
        path = w.step_path("legacy.step")
        header = (
            b"HEADER;\nFILE_DESCRIPTION(('a;''b'),'2;1');FILE_NAME('example');"
            b"/* ignored; */ FILE_SCHEMA(('AUTOMOTIVE_DESIGN { 1 0 10303 214 3 1 1 1 }'));"
        )
        path.write_bytes(STEP.replace(b"HEADER;", header))
        return path, settings

    def test_legacy_ap214_import(self):
        path, settings = self.legacy_fixture()
        self.stage("import_step", {"path": path.name, "digest": w.step_digest(path)})
        b = self.session.DexManager.CreateStep214Importer.return_value
        b.Commit.side_effect = lambda: self.part.Bodies.append(self.body)
        self.execute()
        b.Destroy.assert_called_once()
        self.assertEqual(b.ImportTo, self.nx.Step214Importer.ImportToOption.WorkPart)
        self.assertFalse(b.FileOpenFlag)
        self.assertTrue(b.FlattenAssembly and b.ProcessHoldFlag and b.ObjectTypes.Solids)
        self.assertEqual(b.SettingsFile, str(settings))
        self.assertEqual(Path(b.InputFile).parent, Path(b.OutputFile).parent)
        self.assertNotEqual(Path(b.InputFile).parent, path.parent)
        self.assertFalse(Path(b.InputFile).parent.exists())
        self.part.Save.assert_not_called()

    def test_legacy_rejects_unknown_schema_and_settings(self):
        path, settings = self.legacy_fixture()
        good = path.read_bytes()
        for bad in (
            STEP,
            good.replace(b"214", b"242"),
            good.replace(b"AUTOMOTIVE_DESIGN", b"CONFIG_CONTROL_DESIGN"),
            good.replace(b"FILE_SCHEMA", b"/* FILE_SCHEMA */ FILE_OTHER"),
            good.replace(b"FILE_SCHEMA", b"FILE_SCHEMA(('OTHER'));FILE_SCHEMA"),
            good.replace(b"FILE_SCHEMA((", b"FILE_SCHEMA(('OTHER',"),
            good.replace(b"HEADER;", b"HEADER;" + b" " * 65536),
        ):
            path.write_bytes(bad)
            with self.assertRaises(ValueError):
                w.exchange(self.nx, self.session, "import_step",
                           dict(path=path.name, digest=w.step_digest(path)))
        path.write_bytes(good)
        settings.unlink()
        self.stage("import_step", {"path": path.name, "digest": w.step_digest(path)})
        approve = Mock()
        with self.assertRaises(ValueError):
            self.execute(approve)
        approve.assert_not_called()
        self.session.DexManager.CreateStep214Importer.assert_not_called()

    def test_changed_import(self):
        path = w.step_path("demo.step")
        path.write_bytes(STEP)
        self.part.Bodies = []
        self.stage("import_step", {"path": path.name, "digest": w.step_digest(path)})

        def change(_):
            path.write_bytes(STEP.replace(b"DATA;", b"DATA; "))
            return True

        with self.assertRaises(ValueError):
            self.execute(change)
        self.session.DexManager.CreateStepImporter.assert_not_called()

    def test_drawing(self):
        self.stage(
            "sheet",
            {
                "name": "Plate",
                "size": "A4",
                "scale": 1.0,
                "projection": "first",
                "model_view": "Top",
            },
        )
        self.execute()
        self.assertEqual(self.read("nx_list_drafting_views")["views"][0]["id"], "81")
        for i, e in enumerate(self.body.GetEdges()):
            e.GetVertices.return_value = [
                NS(X=100.0 * i, Y=0.0, Z=0.0),
                NS(X=100.0 * i, Y=60.0, Z=0.0),
            ]
            e.SolidEdgeType = self.nx.Edge.EdgeType.Linear
        b = self.part.Dimensions.CreateRapidDimensionBuilder.return_value
        b.Commit.side_effect = lambda: self.dims.append(
            NS(Tag=9, ComputedSize=100.0, Name="Length")
        )
        self.stage(
            "dimension",
            {
                "target": "1",
                "first": 0,
                "second": 1,
                "view": "81",
                "x": 30,
                "y": 100,
                "measurement": "horizontal",
            },
            self.snapshot,
        )
        self.execute()
        self.assertEqual(
            self.read("nx_list_dimensions")["dimensions"][0]["value"], 100.0
        )
        b.Destroy.assert_called_once()

    def test_documented_inventory(self):
        import asyncio
        import re

        from serve import create

        root = Path(w.__file__).resolve().parent
        doc = (root / "README.md").read_text(encoding="utf8")
        matrix = (root / "MIGRATION.md").read_text(encoding="utf8")
        old = {
            s.split(chr(96))[1]
            for s in matrix.splitlines()
            if s.startswith("| " + chr(96)) and "待迁移" not in s
        }
        found = set()

        async def inspect():
            for role, count in re.findall(
                r"^\| (\w+)(?: --root 安装目录)? \| (\d+) \|", doc, re.MULTILINE
            ):
                registered = await create(role, root, root / "unused").list_tools()
                self.assertEqual(len(registered), int(count))
                for item in registered:
                    self.assertNotIn(item.name, found)
                    found.add(item.name)

        asyncio.run(inspect())
        self.assertEqual(
            found - old,
            {
                "prepare_test_box",
                "nx_task_status",
                "nx_part_info",
                "discard_draft",
                "nx_sheet_bodies",
                "check_dimension_tolerance",
                "nx_task_history",
                "nx_live_capabilities",
                "dev_discover_nx",
                "nx_list_planes",
                "nx_background_inspect",
                "nx_background_compare_holes",
                "nx_background_select",
                "nx_background_preview_chamfer",
                "nxak_journal_review",
                "nxak_check_surface",
                "nxak_operation_info",
                "nxak_plan_program",
            },
        )
        self.assertEqual(old - found, set())

    def test_update_failure(self):
        snapshot = self.read("nx_params:8")["snapshot"]
        self.stage("param", {"target": "8", "values": {"p1": 13}}, snapshot)
        self.session.UpdateManager.DoUpdate.return_value = 1
        with self.assertRaises(RuntimeError):
            self.execute()
        self.session.UndoToMark.assert_called_once()

    def test_modified_source(self):
        path, b = self.export()
        self.part.IsModified = True
        with self.assertRaises(ValueError):
            self.execute()
        self.assertFalse(path.exists())
        b.Commit.assert_not_called()

    def test_export_outside_workspace(self):
        path, b = self.export()
        outside = Path.home() / "origin.prt"
        outside.touch()
        self.part.FullPath = str(outside)
        with self.assertRaises(ValueError):
            self.execute()
        self.assertFalse(path.exists())
        b.Commit.assert_not_called()

    def radial(self, kind):
        edge = self.body.GetEdges()[0]
        edge.SolidEdgeType = self.nx.Edge.EdgeType.Circular
        edge.GetVertices.return_value = [NS(X=10, Y=0, Z=0)]
        self.stage(
            "radial",
            {
                "target": "1",
                "view": "81",
                "index": 0,
                "measurement": kind,
                "x": 20,
                "y": 30,
                "expected": 10 if kind == "radius" else 20,
            },
            self.snapshot,
        )
        return self.part.Dimensions.CreateRadialDimensionBuilder.return_value

    def test_radial(self):
        for kind, value in [("radius", 10), ("diameter", 20)]:
            b = self.radial(kind)
            b.Commit.side_effect = lambda value=value: self.dims.append(
                NS(Tag=value, ComputedSize=value)
            )
            self.execute()
            modes = self.nx.Annotations.DimensionMeasurementBuilder.MeasurementMethod
            self.assertEqual(
                b.Measurement.Method,
                modes.Radial if kind == "radius" else modes.Diametral,
            )
            b.Destroy.assert_called_once()
            b.reset_mock()

    def test_radial_mismatch(self):
        b = self.radial("diameter")
        b.Commit.side_effect = lambda: self.dims.append(NS(Tag=11, ComputedSize=10))
        with self.assertRaises(RuntimeError):
            self.execute()
        b.Destroy.assert_called_once()
        self.session.UndoToMark.assert_called_once()

    def test_radial_non_circular(self):
        b = self.radial("radius")
        self.body.GetEdges()[0].SolidEdgeType = self.nx.Edge.EdgeType.Linear
        with self.assertRaises(ValueError):
            self.execute()
        b.Commit.assert_not_called()

    def stage_refresh(self):
        sheet = self.part.DrawingSheets.CurrentDrawingSheet
        sheet.Tag = 88
        info = self.read("nx_list_drafting_views")
        self.stage("refresh", {"sheet": info["sheet_id"]}, info["snapshot"])
        return sheet

    def test_expression_values_use_nx_numbers_only(self):
        items = [NS(Name="l", Value=12.5, RightHandSide="25/2", Units=NS(Name="Millimeter")),
                 NS(Name="note", Value=None, RightHandSide="123", Units=None)]
        self.part.Expressions = MagicMock()
        self.part.Expressions.GetVisibleExpressions.return_value = items
        values = self.read("nx_expression_values")["expressions"]
        self.assertEqual(values[0], dict(name="l", value=12.5, formula="25/2", unit="Millimeter"))
        self.assertIsNone(values[1]["value"])
        self.part.Expressions.GetVisibleExpressions.return_value = items * 51
        with self.assertRaises(ValueError):
            self.read("nx_expression_values")

    def test_no_active_sheet_is_readable_but_has_no_write_target(self):
        self.part.DrawingSheets.CurrentDrawingSheet = None
        result = self.read("nx_list_drafting_views")
        self.assertEqual(result, dict(views=[], partial=False, sheet_id=None,
                                      snapshot=None, no_active_sheet=True))
        with self.assertRaisesRegex(ValueError, "open a drawing sheet"):
            w.view_state(self.part)

    def test_refresh(self):
        sheet = self.stage_refresh()
        self.execute()
        self.part.DraftingViews.UpdateViews.assert_called_once_with(
            self.nx.Drawings.DraftingViewCollection.ViewUpdateOption.OutOfDate, sheet
        )

    def test_refresh_switched_sheet(self):
        sheet = self.stage_refresh()

        def switch(_):
            sheet.Tag = 9
            return True

        with self.assertRaises(ValueError):
            self.execute(switch)
        self.part.DraftingViews.UpdateViews.assert_not_called()

    def test_refresh_view_changed(self):
        sheet = self.stage_refresh()
        self.part.DraftingViews.UpdateViews.side_effect = lambda *_: (
            sheet.GetDraftingViews.return_value.clear()
        )
        with self.assertRaises(RuntimeError):
            self.execute()
        self.session.UndoToMark.assert_called_once()

    def project(self, x=150):
        sheet = self.part.DrawingSheets.CurrentDrawingSheet
        sheet.Tag = 88
        sheet.Length = 297
        sheet.Height = 210
        info = self.read("nx_list_drafting_views")
        self.stage(
            "project", {"sheet": "88", "view": "81", "x": x, "y": 80}, info["snapshot"]
        )
        return self.part.DraftingViews.CreateProjectedViewBuilder.return_value

    def test_project(self):
        b = self.project()
        sheet = self.part.DrawingSheets.CurrentDrawingSheet
        b.Commit.side_effect = lambda: sheet.GetDraftingViews.return_value.append(
            NS(Tag=82)
        )
        self.execute()
        self.assertIs(b.Parent.View.Value, self.view)
        b.Destroy.assert_called_once()

    def test_project_outside(self):
        b = self.project(300)
        with self.assertRaises(ValueError):
            self.execute()
        b.Commit.assert_not_called()

    def test_project_changed_sheet(self):
        b = self.project()

        def switch(_):
            self.part.DrawingSheets.CurrentDrawingSheet.Tag = 9
            return True

        with self.assertRaises(ValueError):
            self.execute(switch)
        b.Commit.assert_not_called()

    def test_project_missing_view(self):
        self.project()
        with self.assertRaises(RuntimeError):
            self.execute()
        self.session.UndoToMark.assert_called_once()

    def deletion(self, kind="delete_body", faces=None):
        from engineering_tools import submit

        self.part.Bodies.append(mockbody(2))
        self.body.GetFaces.return_value.append(NS(Tag=101))
        snap = ops.inspect(self.nx, self.session, "nx_measure")["snapshot"]
        params = {"target": "1"}
        if faces is not None:
            params["faces"] = faces
        submit(kind, params, snap)
        if kind == "delete_body":
            self.body.GetFeatures.return_value = [self.feature]
            self.feature.GetChildren.return_value = []
            self.feature.GetAllChildren.return_value = []
            self.feature.GetEntities.return_value = [self.body]
            self.feature.GetBodies.return_value = [self.body]
            self.neighbor = Mock(Tag=99)
            self.part.Features.__iter__.return_value = [self.feature, self.neighbor]
            return self.uf.Modeling.DeleteFeature

    def remove_selected(self, tags):
        self.assertEqual(tags, [self.feature.Tag])
        self.part.Features.__iter__.return_value = [self.neighbor]
        self.part.Bodies.pop(0)

    def test_delete_body(self):
        api = self.deletion()
        self.feature.GetEntities.return_value = []
        api.side_effect = self.remove_selected
        self.execute()
        api.assert_called_once_with([self.feature.Tag])
        self.assertEqual([obj.Tag for obj in self.part.Bodies], [2])

    def test_delete_shared_feature(self):
        api = self.deletion()
        self.feature.GetBodies.return_value = list(self.part.Bodies)
        with self.assertRaisesRegex(ValueError, "shared"):
            self.execute()
        api.assert_not_called()

    def test_delete_dependent_feature(self):
        api = self.deletion()
        self.feature.GetAllChildren.return_value = [self.neighbor]
        with self.assertRaisesRegex(ValueError, "dependent"):
            self.execute()
        api.assert_not_called()

    def test_delete_child_added_during_review(self):
        api = self.deletion()
        def new_dependency(_):
            self.feature.GetAllChildren.return_value = [self.neighbor]
            return True
        with self.assertRaisesRegex(ValueError, "dependent"):
            self.execute(new_dependency)
        self.session.SetUndoMark.assert_not_called()
        api.assert_not_called()

    def test_delete_unverified_children(self):
        api = self.deletion()
        self.feature.GetAllChildren = None
        with self.assertRaisesRegex(ValueError, "complete child"):
            self.execute()
        api.assert_not_called()

    def test_delete_side_output(self):
        api = self.deletion()
        self.feature.GetEntities.return_value = [self.body, NS(Tag=555)]
        with self.assertRaisesRegex(ValueError, "shared"):
            self.execute()
        api.assert_not_called()

    def test_delete_multiple_owners(self):
        api = self.deletion()
        self.body.GetFeatures.return_value = [self.feature, self.neighbor]
        with self.assertRaisesRegex(ValueError, "single owning"):
            self.execute()
        api.assert_not_called()

    def test_delete_unexpected_feature_change(self):
        api = self.deletion()
        def wrong(tags):
            self.remove_selected(tags)
            self.part.Features.__iter__.return_value = []
        api.side_effect = wrong
        with self.assertRaisesRegex(RuntimeError, "feature changes"):
            self.execute()
        self.session.UndoToMark.assert_called_once()

    def test_delete_wrong_body(self):
        api = self.deletion()
        def wrong(tags):
            self.part.Features.__iter__.return_value = [self.neighbor]
            self.part.Bodies.pop(1)
        api.side_effect = wrong
        with self.assertRaisesRegex(RuntimeError, "unexpected bodies"):
            self.execute()
        self.session.UndoToMark.assert_called_once()

    def test_delete_neighbor_changed(self):
        api = self.deletion()
        self.uf.Modeling.AskMassProps3d.side_effect = lambda tags, *_: (
            [184.0, next(body.vol for body in self.part.Bodies if body.Tag == tags[0]) / 1000],
            [],
        )
        def change(tags):
            self.remove_selected(tags)
            self.part.Bodies[0].vol = 3000

        api.side_effect = change
        with self.assertRaisesRegex(RuntimeError, "another solid"):
            self.execute()
        self.session.UndoToMark.assert_called_once()

    def test_delete_last_body(self):
        from engineering_tools import submit

        submit("delete_body", {"target": "1"}, self.snapshot)
        with self.assertRaises(ValueError):
            self.execute()
        self.session.SetUndoMark.assert_not_called()

    def test_delete_face(self):
        self.deletion("delete_face", ["100"])
        b = self.part.Features.CreateDeleteFaceBuilder.return_value
        b.CommitFeature.side_effect = lambda: self.body.GetFaces.return_value.pop(0)
        self.execute()
        self.assertTrue(b.Heal)
        b.Destroy.assert_called_once()

    def test_delete_foreign_face(self):
        self.deletion("delete_face", ["200"])
        with self.assertRaises(ValueError):
            self.execute()
        self.session.SetUndoMark.assert_not_called()
