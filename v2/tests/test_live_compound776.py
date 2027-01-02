# SPDX-License-Identifier: LicenseRef-NXAK-Personal-1.1
"""Offline transaction tests. No real windows, authorization or NX evidence."""
import ast
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace as N
from unittest import TestCase
from unittest.mock import Mock, patch

import live_compound776 as live


BOX = dict(op="box", l=20, w=12, h=5)
HOLE = dict(op="hole", x=8, y=8, d=4, top=5, depth=5, through=True)
PARAMS = dict(steps=[BOX, HOLE], expected_mm3=1200-20*3.141592653589793)
TASK = "ab"*16


class Review(TestCase):
    def test_embedded_grammar(self):
        ast.parse(Path(live.__file__).read_bytes(), feature_version=(3, 7))
        self.assertTrue({"internal_thread776","constrained776","outline776","sketch703"} <= set(live.SOURCES))

    def test_shared_native_bases(self):
        import math
        binding = live.binding()
        cases = [
            (dict(op="section_loft", axis="Y", sections=[
                dict(at=-4, radius=8, center=[0, 0]), dict(at=2, radius=5, center=[3, 0]),
                dict(at=14, radius=5, center=[0, 0])]), math.pi*558),
            (dict(op="path_sweep", points=[[0,0,0],[60,0,0],[60,50,0],[60,50,40]],
                  bend_radii=[10,12], od=8, id=4), 12*math.pi*(106+11*math.pi))]
        for row, volume in cases:
            params = dict(steps=[row], expected_mm3=volume)
            self.assertEqual(live.review(params, binding)["operations"], 1)
            with self.assertRaises(ValueError):
                live.review(dict(params, expected_mm3=volume+1), binding)
            with self.assertRaises(ValueError):
                live.review(dict(params, steps=[BOX, row]), binding)

    def test_no_cache_injection(self):
        binding = live.binding()
        poison = Mock()
        with patch.dict(sys.modules, dict.fromkeys(live.SOURCES, poison)):
            summary = live.review(PARAMS, binding)
            self.assertEqual(summary["operations"], 2)
            self.assertFalse(poison.mock_calls)
            self.assertIs(sys.modules["solid_ops"], poison)
            self.assertEqual(live.review(dict(steps=[dict(op="section_prism",axis="Z",lo=0,hi=1,
                vertices=[[0,0],[5,0],[5,5],[0,5]])], expected_mm3=25), binding)["operations"], 1)
            compound, shapes = live._engine(binding)
            for op in compound.NATIVE_OPS:
                self.assertIn(compound._native(op).__name__, live.SOURCES)
            self.assertEqual(compound._native("detailed_thread", {"internal":True}).__name__,
                             "internal_thread776")
            with self.assertRaises(ValueError):
                shapes._load("outside")
            self.assertFalse(poison.mock_calls)

    def test_incompatible_or_untrusted(self):
        bound = live.binding()
        for row in ({"op":"script","source":"print(1)"}, dict(BOX, path="x"), {"op":"save"},
                    {"op":"freeform"}, {"op":"prism"}, {"op":"arc_extrude"}):
            with self.subTest(operation=row["op"]), self.assertRaises(ValueError):
                live.review(dict(PARAMS, steps=[row,HOLE]), bound)
        with self.assertRaisesRegex(ValueError, "engine changed"):
            live.review(PARAMS, "0"*64)
        with self.assertRaises(ValueError):
            live._target("../model")
        with self.assertRaises(ValueError):
            live.review(dict(PARAMS, source="text"), bound)

    def test_expanded_dispatch_parity(self):
        import runtime774
        compound, shapes = live._engine(live.binding())
        self.assertEqual(set(compound.BASE_OPS), set(live._NATIVE_BASE))
        self.assertEqual(set(compound.FINAL_OPS), set(live._NATIVE_FINAL))
        self.assertEqual(set(compound.NATIVE_OPS),
                         set(live._NATIVE_BASE + live._NATIVE_NEXT + live._NATIVE_FINAL))
        self.assertEqual(set(shapes.ops.SHAPES), set(live._SOLIDS))
        for op in runtime774.CSHARP_ONLY_STEPS + ("script", "grid", "circle"):
            self.assertFalse(any(live.allowed_step(op, i, 3) for i in (1, 2, 3)))
        for op in compound.PYTHON_OPS:
            self.assertTrue(any(live.allowed_step(op, i, 3) for i in (1, 2, 3)))
        for op in compound.FINAL_OPS:
            self.assertFalse(live.allowed_step(op, 2, 3))
        self.assertFalse(live.allowed_step("hole", 1, 2))
        self.assertFalse(live.allowed_step("box", 1, 1))

    def test_expanded_grid(self):
        grid = dict(HOLE, op="grid",rows=1,cols=2,pitch_x=6,pitch_y=0)
        result = live.review(dict(PARAMS, steps=[BOX, grid], expected_mm3=1200-40*3.141592653589793),
                             live.binding())
        self.assertEqual(result["operations"], 3)

    def test_source_change_rejected(self):
        identity, sources = live._snapshot()
        sources["compound69"] = b"invalid"
        with patch.object(live, "_snapshot", return_value=("0"*64, sources)):
            with self.assertRaisesRegex(ValueError, "engine changed"):
                live.review(PARAMS, identity)


class Transaction(TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        home = Path(temp.name).resolve()
        (home / ".nxak-v2").mkdir()
        home_patch = patch.object(live.Path, "home", return_value=home)
        home_patch.start()
        self.addCleanup(home_patch.stop)
        self.part = N(Tag=56, Bodies=[], Features=[], Curves=[], Sketches=[], Expressions=[], Points=[],
                      ComponentAssembly=N(RootComponent=None), PartUnits=1)
        self.nx = N(Part=N(Units=N(Millimeters=1)), BasePart=N(Units=N(Millimeters=1)),
                    Session=N(MarkVisibility=N(Visible=1)), UF=N(UFSession=N(GetUFSession=lambda:None)))
        self.parts = N(NewDisplay=Mock(side_effect=self.new))
        self.session = N(Parts=self.parts, SetUndoMark=Mock(return_value=91),
                         UndoToMark=Mock(side_effect=self.undo))
        self.identity = live.binding()
        self.plan = live.review(PARAMS, self.identity)
        self.guard = Mock(return_value=None)
        self.progress = Mock()
        self.compound, self.shapes = live._engine(self.identity)
        engine = patch.object(live, "_engine", return_value=(self.compound, self.shapes))
        engine.start()
        self.addCleanup(engine.stop)
        self.shapes.ops.create = self.create
        self.shapes.ops.combine = self.combine
        self.shapes.ops.measure = lambda uf, body: dict(body.reading)

    def new(self, name, units):
        self.part.FullPath = name
        self.parts.Work = self.parts.Display = self.part
        return self.part

    def undo(self, mark, name):
        self.assertEqual(mark, 91)
        self.part.Bodies.clear()
        self.part.Features.clear()

    def create(self, nx, part, op, params):
        size = self.shapes.ops.volume(op, params)
        body = N(Tag=len(part.Bodies)+1,IsSolidBody=True,
                 reading=dict(volume_mm3=size,area_mm2=800.,face_count=6, bounds_mm=[0,0,0,20,12,5]))
        part.Bodies.append(body)
        part.Features.append(body)

    def combine(self, nx, part, old, tool, mode):
        self.assertEqual(mode, "subtract")
        part.Bodies.remove(tool)
        old.reading["volume_mm3"] -= tool.reading["volume_mm3"]
        old.reading["face_count"] += 1
        old.reading["area_mm2"] += 12*3.141592653589793

    def run_plan(self, params=PARAMS):
        return live.execute(self.nx, self.session, params, self.plan["digest"], TASK,
                            self.identity, self.guard, self.progress)

    def test_same_core_and_progress(self):
        result = self.run_plan()
        self.assertEqual(result["state"], "completed")
        self.assertEqual(result["feature_count"], 2)
        self.assertEqual(result["completed_steps"], 2)
        self.assertAlmostEqual(result["volume_mm3"], PARAMS["expected_mm3"])
        self.assertEqual([c.args[:2] for c in self.progress.call_args_list], [(1,"box"), (2,"hole")])
        self.session.UndoToMark.assert_not_called()
        self.assertFalse(Path(self.part.FullPath).exists())

    def test_native_check_after_last_boolean(self):
        steps = [dict(op="spring", params={"base": 1}), dict(op="native_shell", params={}), HOLE]
        module = Mock()
        module.verify.return_value = {"verified": True}
        with patch.object(self.compound, "_native", return_value=module):
            live._verify_final(self.compound, self.nx, self.session, steps, self.guard)
            self.assertEqual(module.verify.call_count, 2)
            self.assertEqual(module.verify.call_args_list[0].kwargs, {"check_volume": False})
            self.assertEqual(module.verify.call_args_list[1].kwargs, {})
            live._verify_final(self.compound, self.nx, self.session, steps[:1], self.guard)
            self.assertEqual(module.verify.call_args.kwargs, {"check_volume": True})

    def test_invalid_final_native_evidence_rolls_back(self):
        # Treat the final hole as native in this fake engine only, after execution.
        execute = self.compound.execute

        def simulate(*args, **kwargs):
            actual = execute(*args, **kwargs)
            self.compound.NATIVE_OPS += ("hole",)
            return actual

        module = Mock()
        module.verify.return_value = {"verified": 1}
        with patch.object(self.compound, "execute", side_effect=simulate), \
                patch.object(self.compound, "_native", return_value=module):
            result = self.run_plan()
        self.assertEqual(result["state"], "rolled_back")
        self.assertEqual(result["step_index"], 2)
        self.assertFalse(self.part.Bodies)

    def test_no_part_before_authorization(self):
        self.assertEqual(self.run_plan(dict(PARAMS,expected_mm3=100))["state"], "failed")
        self.guard.return_value = False
        self.assertEqual(self.run_plan()["state"], "failed")
        self.parts.NewDisplay.assert_not_called()

    def test_existing_target_not_used(self):
        target = live._target(TASK)
        target.write_bytes(b"existing")
        self.assertEqual(self.run_plan()["state"], "failed")
        self.parts.NewDisplay.assert_not_called()
        self.assertEqual(target.read_bytes(), b"existing")

    def test_undo_on_mid_step_failure(self):
        self.shapes.ops.combine = Mock(side_effect=RuntimeError("failure"))
        result = self.run_plan()
        self.assertEqual(result["state"], "rolled_back")
        self.assertEqual(result["step_index"], 2)
        self.assertFalse(result["retry_allowed"])
        self.assertFalse(self.part.Bodies)
        self.session.UndoToMark.assert_called_once_with(91, None)

    def test_undo_on_timeout(self):
        def expire(*args):
            self.guard.side_effect = TimeoutError()
        self.progress.side_effect = expire
        result = self.run_plan()
        self.assertEqual(result["state"], "rolled_back")
        self.assertEqual(result["step_index"], 1)

    def test_no_undo_after_switch(self):
        def switch(*args):
            self.parts.Work = N(Tag=99)
        self.progress.side_effect = switch
        result = self.run_plan()
        self.assertEqual(result["state"], "rollback_uncertain")
        self.session.UndoToMark.assert_not_called()

    def test_no_undo_after_save(self):
        def save(*args):
            Path(self.part.FullPath).touch()
        self.progress.side_effect = save
        result = self.run_plan()
        self.assertEqual(result["state"], "rollback_uncertain")
        self.session.UndoToMark.assert_not_called()

    def test_residue_is_uncertain(self):
        def leftover(*args):
            self.part.Curves.append(N(Tag=3))
            raise RuntimeError()
        self.progress.side_effect = leftover
        self.assertEqual(self.run_plan()["state"], "rollback_uncertain")
        self.session.UndoToMark.assert_called_once()

    def test_reject_nonempty(self):
        self.part.Sketches.append(N(Tag=2))
        self.assertEqual(self.run_plan()["state"], "rollback_uncertain")
        self.session.SetUndoMark.assert_not_called()
        self.session.UndoToMark.assert_not_called()
