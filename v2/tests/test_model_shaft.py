"""Integration tests across operation selection, preview grants and geometry."""
import json
import math
from pathlib import Path
from unittest import TestCase
from unittest.mock import patch

import model
import check_part

HERE = Path(model.dispatch.__file__).parent


class ShaftRoute(TestCase):
    def setUp(self):
        self.raw = (HERE / "shaft.json").read_bytes()
        self.mixed = (HERE / "mixed.json").read_bytes()

    def test_equivalent_targets(self):
        front = model.offline(self.raw, "preview")
        back = model.offline(self.raw, "create")
        self.assertEqual(front["operations"], ["shaft"])
        for field in ("operations", "params_mm", "expected_mm3"):
            self.assertEqual(front[field], back[field])
        self.assertAlmostEqual(front["expected_mm3"][0], 1720*math.pi)

    def test_batch_projection(self):
        result = model.offline(self.mixed, "create")
        self.assertEqual(result["operations"], ["shaft", "flange", "shaft"])
        for value, expected in zip(result["expected_mm3"],
                [2812*math.pi, 13110*math.pi, math.pi/4*(12.7**2*25.4+19.05**2*12.7)], strict=True):
            self.assertAlmostEqual(value, expected)
        with self.assertRaises(ValueError):
            model.offline(self.mixed, "preview")

    def test_preview_build_bound_to_approval(self):
        key = "a" * 64
        with (patch.object(model.dispatch, "installation", return_value=(HERE, {})),
              patch.object(model.dispatch.route_target, "select_front") as select,
              patch.object(model.dispatch.front, "preview") as preview):
            select.return_value = (type("Writer", (), {"profile": "sample"})(), {"session_pid": 1, "seq": 0})
            for name in ("shaft", "flange"):
                raw = (HERE / (name + ".json")).read_bytes()
                prepared = model.submit(raw, "preview", HERE, preview_key=key)
                self.assertEqual(prepared["plan"]["preview_key"], key)
                self.assertEqual(select.call_args.kwargs["preview_key"], key)
                for changed in (None, "b" * 64):
                    result = model.submit(raw, "preview", HERE, preview_key=changed, approval=prepared["approval"])
                    self.assertEqual(result["error"], "approval_mismatch")
            preview.assert_not_called()

    def test_invalid_preview_build_before_discovery(self):
        with patch.object(model.dispatch, "installation") as discover:
            for intent, key in (("preview", ""), ("preview", False), ("create", "a" * 64)):
                answer = model.submit(self.raw, intent, HERE, preview_key=key)
                self.assertEqual(answer["error"], "check_preview_key")
            discover.assert_not_called()

    def test_no_legacy_preview(self):
        with patch.object(model.dispatch, "installation", return_value=(HERE, {})), \
             patch.object(model.dispatch.route_target, "select_front", side_effect=ValueError) as select, \
             patch.object(model.dispatch.build, "build") as launch:
            answer = model.submit(self.raw, "preview", HERE)
            self.assertEqual(answer["status"], "rejected")
            select.assert_called_once_with(HERE, None, shaft=True)
            launch.assert_not_called()

    def test_plan_not_misidentified(self):
        item = json.loads(self.raw)
        item["operation"] = "flange"
        for intent in ("preview", "create"):
            with self.assertRaises(ValueError):
                model.offline(json.dumps(item).encode(), intent)

    def test_axial_comparison(self):
        rows = [[0, 0, 12, 10, 30, 1], [0, 0, 20, 0, 10, 1]]
        bounds = [0, -10, -10, 30, 10, 10]
        volume = math.pi * 1720
        back = dict(bounds=bounds, units="mm", solid_count=1, face_count=5,
                    cylinders=rows, volume_mm3=volume)
        front = dict(bounds_mm=bounds, cylinders=rows[::-1], volume_mm3=volume)
        with patch.object(check_part.build, "reopen", return_value=back) as reopen:
            result = check_part.check(self.raw, HERE, HERE / "sample.prt", front=front)
            self.assertEqual(result["status"], "verified", result)
            self.assertEqual([r["diameter_mm"] for r in result["segments"]], [20, 12])
            reopen.assert_called_once_with(HERE, HERE / "sample.prt", shaft=True)
            for change in (dict(cylinders=rows[:1]*2), dict(volume_mm3=0),
                           dict(bounds_mm=[0]*6), dict(cylinders=[[0,0,20,0,11,1],rows[0]])):
                bad = check_part.check(self.raw, HERE, HERE / "sample.prt", front=dict(front, **change))
                self.assertEqual(bad["status"], "mismatch")
