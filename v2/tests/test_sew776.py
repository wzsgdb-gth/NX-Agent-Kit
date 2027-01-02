# SPDX-License-Identifier: LicenseRef-NXAK-Personal-1.1
"""Offline accounting and NX adapter doubles only. No NX execution."""
import unittest
from types import SimpleNamespace as NS
from unittest.mock import Mock, patch

import sew776 as sew


def cube():
    sheets = []
    for axis in range(3):
        for offset in (0., 10.):
            def point(u, v):
                xyz = [u, v]
                xyz.insert(axis, offset)
                return xyz
            sheets.append(dict(poles=[[point(u, v) for u in (0., 10.)] for v in (0., 10.)]))
    return dict(sheets=sheets, tolerance_mm=.001, expected_mm3=1000.)


class Sew:
    Suppressed = False

    def __init__(self, body):
        self.body = body

    def GetBodies(self):
        return [self.body]

    def GetFeatureErrorMessages(self):
        return []


class SewReceiptBudget(unittest.TestCase):
    def test_valid_geometry_must_leave_room_for_saved_receipt(self):
        import json
        import background_shapes as shapes
        from model_extensions773 import nxak_check_model
        from tests.test_sew_plan776 import box

        spec = box()
        request = dict(shape="surface_sew", params=spec)
        self.assertEqual(shapes.recipe(request)[2], 1200)
        self.assertEqual(nxak_check_model(**request)["expected_mm3"], 1200)

        # Same six planar faces, now represented by dense degree-four grids.
        # Use explicit unit weights on five faces, implicit units on the sixth.
        for index, sheet in enumerate(spec["sheets"]):
            a, b = sheet["poles"][0]
            c = sheet["poles"][1][0]

            def point(i, j):
                return [round(x+(y-x)*i/11+(z-x)*j/11, 11) for x,y,z in zip(a,b,c)]

            sheet.update(poles=[[point(i,j) for i in range(12)] for j in range(12)],
                         degree_u=4, degree_v=4)
            if index < 5:
                sheet["weights"] = [[1]*12 for _ in range(12)]

        normalized = sew.validate(spec)
        self.assertEqual(len(normalized["sheets"]), 6)
        self.assertEqual(len(shapes.digest(request)), 64)
        # Synthetic receipt accounting only. The ordinary JSON encoder, not
        # compact transport bytes, determines the on-disk reader's limit.
        proof = dict(sew._identity(normalized), volume_mm3=1200., expected_mm3=1200.,
                     tolerance_mm=.001, max_error_mm=0., input_kind="sheet",
                     body_preference="solid", output_multiple_sheets=False, unsewn_count=0)
        saved = dict(request=request, surface=sew.check_report(spec, proof), volume_mm3=1200.)
        self.assertLessEqual(len(json.dumps(request).encode("utf8")), 32768)
        self.assertGreater(len(json.dumps(saved).encode("utf8")), 32768)
        with self.assertRaisesRegex(ValueError, "oversized job"):
            shapes.recipe(request)
        with self.assertRaisesRegex(ValueError, "oversized job"):
            nxak_check_model(**request)


class SewChecks(unittest.TestCase):
    def setUp(self):
        self.spec = cube()
        self.faces = []
        for i in range(6):
            edges = [NS(Tag=tuple(sorted((i, j)))) for j in range(6) if j//2 != i//2]
            self.faces.append(NS(Tag=i, GetEdges=lambda e=edges: e))
        self.body = NS(Tag=9, IsSolidBody=True, IsSheetBody=False, IsBlanked=False,
                       GetFaces=lambda: self.faces)
        self.editor = Mock(Type=1, BodyPreference=2, OutputMultipleSheets=False, Tolerance=.001)
        self.editor.GetUnsewnBodies.return_value = []
        features = MockList(Mock(return_value=self.editor))
        features.append(Sew(self.body))
        self.part = NS(Tag=10, Bodies=[self.body], Features=features)
        self.session = Mock()
        self.session.Parts.Work = self.part
        self.nx = NS(Features=NS(Feature=NS(Null=object()), Sew=Sew, SewBuilder=NS(Types=NS(Sheet=1), BodyPreferenceTypes=NS(Solid=2))),
                     Session=NS(MarkVisibility=NS(Invisible=0)))
        self.m = Mock()
        self.m.AskFaceSelfIntersect.return_value = [0]
        self.m.AskMassProps3d.return_value = [[0., 1.]]
        self.m.AskPointContainment.return_value = 1

        def project(tag, point):
            p = list(point)
            p[tag//2] = 10.*(tag%2)
            return None, p

        self.m.AskFaceParm.side_effect = project
        ctx = patch.object(sew.surface, "_context", return_value=(self.part, NS(Modeling=self.m)))
        ctx.start()
        self.addCleanup(ctx.stop)

    def inspect(self):
        return sew.verify(self.nx, self.session, self.spec)

    def test_proof_bound_to_normalized_surfaces(self):
        proof = self.inspect()
        self.assertEqual(proof["samples"], 54)
        self.assertEqual(proof["volume_mm3"], 1000.)
        self.assertIs(sew.check_report(self.spec, proof), proof)
        for bad in (dict(solid_count=True), dict(verified=1), dict(solid=False), dict(samples=54.),
                    dict(faces=7), dict(extra_field=None), dict(volume_mm3=1001.),
                    dict(volume_mm3=float("nan")), dict(expected_mm3=999.),
                    dict(tolerance_mm=.002), dict(max_error_mm=.0011), dict(unsewn_count=1),
                    dict(spec_sha256="x"), dict(max_error_mm=-1.), dict(unsewn_count=False),
                    dict(input_kind="solid"), dict(body_preference="sheet"),
                    dict(output_multiple_sheets=0), dict(tolerance_mm=float("nan"))):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                sew.check_report(self.spec, dict(proof, **bad))
        moved = cube()
        for s in moved["sheets"]:
            for row in s["poles"]:
                for point in row:
                    point[0] += 5
        with self.assertRaises(ValueError):
            sew.check_report(moved, proof)

    def test_edit_existing_only_for_readback(self):
        self.editor.Tolerance = .0010000000000001
        report = self.inspect()
        self.part.Features.CreateSewBuilder.assert_called_once_with(self.part.Features[-1])
        self.assertEqual(report["tolerance_mm"], self.editor.Tolerance)
        self.assertEqual(report["input_kind"], "sheet")
        self.assertEqual(report["body_preference"], "solid")
        self.assertIs(report["output_multiple_sheets"], False)
        self.assertEqual(report["unsewn_count"], 0)
        self.editor.GetUnsewnBodies.assert_called_once_with()
        self.editor.Destroy.assert_called_once_with()
        self.editor.CommitFeature.assert_not_called()
        self.editor.Commit.assert_not_called()
        self.editor.Validate.assert_not_called()

    def test_invalid_editor_always_destroyed(self):
        for key, value in (("Tolerance", .002), ("Type", 2), ("BodyPreference", 1),
                           ("OutputMultipleSheets", True)):
            with self.subTest(field=key), patch.object(self.editor, key, value):
                self.editor.reset_mock()
                with self.assertRaisesRegex(ValueError, "feature"):
                    self.inspect()
                self.editor.Destroy.assert_called_once_with()
                self.editor.CommitFeature.assert_not_called()
        self.editor.reset_mock()
        self.editor.GetUnsewnBodies.return_value = [self.body]
        with self.assertRaisesRegex(ValueError, "settings"):
            self.inspect()
        self.editor.Destroy.assert_called_once_with()
        self.editor.reset_mock()
        self.editor.GetUnsewnBodies.side_effect = RuntimeError("unavailable")
        with self.assertRaisesRegex(RuntimeError, "unavailable"):
            self.inspect()
        self.editor.Destroy.assert_called_once_with()
        self.m.AskMassProps3d.assert_not_called()

    def test_small_volume_does_not_get_absolute_error_waiver(self):
        spec = cube()
        for sheet in spec["sheets"]:
            for row in sheet["poles"]:
                for xyz in row:
                    xyz[:] = [v*.0005 for v in xyz]
        spec.update(tolerance_mm=.0001, expected_mm3=.005**3)
        proof = dict(self.inspect(), **sew._identity(sew.validate(spec)))
        proof.update(expected_mm3=spec["expected_mm3"], tolerance_mm=spec["tolerance_mm"],
                     volume_mm3=2*spec["expected_mm3"])
        with self.assertRaisesRegex(ValueError, "volume"):
            sew.check_report(spec, proof)

    def test_hidden_sheet_or_non_solid(self):
        self.part.Bodies.append(NS(IsBlanked=True, IsSheetBody=True))
        with self.assertRaisesRegex(ValueError, "residual"):
            self.inspect()
        self.part.Bodies.pop()
        self.body.IsSolidBody = False
        with self.assertRaises(ValueError):
            self.inspect()

    def test_no_native_feature(self):
        self.part.Features = []
        with self.assertRaisesRegex(ValueError, "native"):
            self.inspect()

    def test_topology_or_surface_failure(self):
        self.faces[0].GetEdges()[0].Tag = "broken"
        with self.assertRaisesRegex(ValueError, "boundary"):
            self.inspect()
        self.m.AskFaceSelfIntersect.return_value = [1]
        with self.assertRaisesRegex(ValueError, "self-intersecting"):
            self.inspect()

    def test_same_volume_wrong_face(self):
        self.m.AskFaceParm.side_effect = lambda tag, point: (None, point)
        with self.assertRaisesRegex(ValueError, "ambiguous"):
            self.inspect()

    def test_reject_wrong_mass(self):
        self.m.AskMassProps3d.return_value = [[0., .98]]
        with self.assertRaisesRegex(ValueError, "volume"):
            self.inspect()

    def builder(self, modern):
        props = ["TargetBodiesCollector", "ToolBodiesCollector", "KeepTarget", "KeepTool",
                 "OptimizeFaces"] if modern else ["TargetBodies", "ToolBodies"]
        b = Mock(spec=props+["Validate", "CommitFeature", "GetUnsewnBodies", "Destroy"])
        b.Validate.return_value = True
        b.GetUnsewnBodies.return_value = []
        self.part.Features = Mock()
        self.part.Features.CreateSewBuilder.return_value = b
        self.part.ScRuleFactory = Mock()
        return b

    def test_both_selection_interfaces(self):
        for modern in (False, True):
            b = self.builder(modern)
            sew._commit(self.nx, self.part, list(range(6)), .001)
            self.part.Features.CreateSewBuilder.assert_called_once_with(self.nx.Features.Feature.Null)
            if modern:
                self.part.ScRuleFactory.CreateRuleBodyDumb.assert_called_with([1,2,3,4,5], True)
                self.assertEqual(b.TargetBodiesCollector.ReplaceRules.call_count, 1)
                self.assertEqual(b.ToolBodiesCollector.ReplaceRules.call_count, 1)
                self.assertFalse(b.KeepTarget or b.KeepTool or b.OptimizeFaces)
            else:
                b.TargetBodies.Add.assert_called_once_with(0)
                self.assertEqual(b.ToolBodies.Add.call_count, 5)
            self.assertEqual((b.Type, b.BodyPreference, b.OutputMultipleSheets, b.Tolerance),
                             (1, 2, False, .001))
            b.CommitFeature.assert_called_once_with()
            b.Destroy.assert_called_once_with()

    def test_undo_all_sources_if_partial_sew(self):
        b = self.builder(True)
        b.GetUnsewnBodies.return_value = [2]
        self.part.Features = MockList(self.part.Features.CreateSewBuilder)
        self.part.Bodies = []
        self.session.SetUndoMark.return_value = 23
        sheets = [NS(Tag=i, IsSheetBody=True, IsSolidBody=False) for i in range(6)]
        with patch.object(sew.surface, "_create_checked", side_effect=sheets) as create:
            with self.assertRaisesRegex(ValueError, "unjoined"):
                sew.apply(self.nx, self.session, self.spec)
        self.assertEqual(create.call_count, 6)
        b.Destroy.assert_called_once_with()
        self.session.UndoToMark.assert_called_once_with(23, None)
        self.session.DeleteUndoMark.assert_called_once_with(23, None)

    def test_no_existing_part(self):
        with self.assertRaisesRegex(ValueError, "empty"):
            sew.apply(self.nx, self.session, self.spec)
        self.session.SetUndoMark.assert_not_called()


class MockList(list):
    def __init__(self, create):
        super().__init__()
        self.CreateSewBuilder = create
