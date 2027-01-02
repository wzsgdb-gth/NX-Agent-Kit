# SPDX-License-Identifier: LicenseRef-NXAK-Personal-1.1
"""Exercise the in-process MCP boundary; no external services or CAD license."""
import json
import unittest

from mcp.server.fastmcp import FastMCP

import surface_tools776 as tools


def sheet(x=0, z=0):
    return {"poles": [[[x, 0, z], [x+1, 0, z]], [[x, 1, z], [x+1, 1, z]]]}


def seam():
    return dict(a=sheet(), edge_a="u1", b=sheet(1), edge_b="u0")


class SurfaceMenuTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.menu = FastMCP("surface-test")
        tools.register(self.menu)

    async def call(self, params):
        _, report = await self.menu.call_tool("nxak_check_surface", {"params": params})
        self.assertFalse(report["execution_verified"] or report["submitted"] or report["model_modified"])
        self.assertTrue(report["sampled_only"])
        return report

    async def test_one_tool_and_points(self):
        entry, = await self.menu.list_tools()
        self.assertEqual(entry.name, "nxak_check_surface")
        self.assertEqual(entry.inputSchema["required"], ["params"])
        report = await self.call(dict(a=sheet(), uv=[[.25, .5], [1, 1]]))
        self.assertTrue(report["regular_at_samples"])
        self.assertEqual(report["points"][0]["point_mm"], [.25, .5, 0])
        self.assertEqual(report["form"], "bezier")
        self.assertEqual(report["samples"], 9)

    async def test_revolved_surface_plan(self):
        spec = {"origin":[0,0,0],"axis":[0,0,1],"radial":[1,0,0],"angle_deg":225,"poles":[[10,0],[13,5],[8,12]],"degree":2,"weights":[1,0.8,1]}
        result = await self.call(dict(revolve=spec, uv=[[0,0],[1,1]]))
        self.assertEqual(result["submit_arguments"]["shape"],"surface_patch")
        self.assertEqual(result["points"][0]["point_mm"],[10,0,0])
        self.assertTrue(result["rational"])
        self.assertEqual(result["conversion"]["arc_spans"],3)
        with self.assertRaises(ValueError):
            tools.nxak_check_surface(dict(revolve=spec, a=sheet()))

    async def test_boundary_generators(self):
        cases = dict(ruled={"curves":[{"degree":2,"poles":[[10,0,0],[10,10,0],[0,10,0]],"weights":[1,0.7071067811865476,1]},{"degree":2,"poles":[[12,0,15],[12,4,16],[5,12,17],[0,12,15]],"knots":[0,0,0,0.4,1,1,1]}]},
                     coons={"u0":[[0,0,0],[0,30,0]],"u1":[[40,0,0],[40,15,4],[40,30,0]],"v0":[[0,0,0],[20,0,5],[40,0,0]],"v1":[[0,30,0],[40,30,0]]})
        for key, spec in cases.items():
            result = await self.call({key:spec})
            self.assertEqual(result["submit_arguments"]["shape"], "surface_patch")
            self.assertEqual(result["construction"],key)
        with self.assertRaises(ValueError):
            tools.nxak_check_surface(cases)

    async def test_bridge_checks_both_seams(self):
        report = await self.call(dict(bridge={"a":{"poles":[[[0,0,0],[10,0,0]],[[0,8,0],[10,8,0]]]},"edge_a":"u1","b":{"poles":[[[20,0,2],[30,0,2]],[[20,8,2],[30,8,2]]]},"edge_b":"u0","continuity":"g2"}))
        self.assertEqual(report["submit_arguments"]["shape"], "surface_patch")
        for key in ("a","b"):
            self.assertIs(report["conversion"]["seams"][key]["g2"],True)

    async def test_nurbs(self):
        p = dict(poles=[[[i, j, i*j] for i in range(4)] for j in range(3)],
                 degree_u=2, knots_u=[0, 0, 0, .4, 1, 1, 1], weights=[[1, 2, 1, 1]]*3)
        r = await self.call(dict(a=p))
        self.assertTrue(r["rational"])
        self.assertEqual(r["form"], "nurbs")
        self.assertEqual(r["samples"], 15)

    async def test_report_mismatch(self):
        r = await self.call(seam())
        self.assertTrue(r["g0"] and r["g1"] and r["g2"])
        r = await self.call(dict(seam(), b=sheet(1, .01)))
        self.assertFalse(r["g0"])
        self.assertAlmostEqual(r["peak"]["gap_mm"], .01)

    async def test_singular_report_bounded(self):
        p = dict(poles=[[[0, i+j, 0] for i in range(12)] for j in range(12)],
                 degree_u=5, degree_v=5, weights=[[1]*12]*12)
        r = await self.call(dict(a=p))
        self.assertFalse(r["regular_at_samples"])
        self.assertGreater(r["singular_count"], len(r["singular_uv"]))
        r = await self.call(dict(seam(), a=p, b=p, edge_b="u1", samples_per_span=16))
        self.assertIsNone(r["g1"])
        self.assertEqual(len(r["singular_samples"]), 8)
        self.assertLess(len(json.dumps(r, allow_nan=False)), 8192)

    def test_reject_invalid_requests(self):
        for request in ({}, {"a": sheet(), "save": True}, dict(seam(), uv=[[0, 1]]),
                        dict(a=sheet(), edge_a="v1"), dict(a=sheet(), uv=[[True, 0]]),
                        dict(a=sheet(), uv=[[0, 1]]*17), dict(a=sheet(), uv=[[.5, float("nan")]]),
                        dict(seam(), samples_per_span=17), dict(seam(), reverse="true"),
                        dict(seam(), gap_mm=-1), dict(a=[[[[[[[[0]]]]]]]]),
                        dict(a=dict(sheet(), path="/file"))):
            with self.subTest(request=request), self.assertRaises(ValueError):
                tools.nxak_check_surface(request)

    async def test_sew_estimate_and_recipe(self):
        import background_shapes
        from tests.test_sew_plan776 import curved_box
        spec = curved_box()
        expected = spec.pop("expected_mm3")
        result = await self.call(dict(sew=spec))
        self.assertEqual(result["mode"], "sew")
        self.assertEqual(result["scope"], "plan_volume_estimate")
        self.assertIn("not_whole_part_verification", result["limitations"])
        self.assertEqual(result["sheet_count"], 6)
        report = result["seam_report"]
        self.assertTrue(report["sampled_only"] and report["complete"])
        self.assertEqual(report["edges"], 12)
        self.assertGreater(report["max_angle_deg"], 80)
        self.assertAlmostEqual(result["estimated_mm3"], expected)
        args = result["submit_arguments"]
        self.assertEqual(args["shape"], "surface_sew")
        self.assertEqual(args["params"], dict(spec, expected_mm3=result["estimated_mm3"]))
        self.assertAlmostEqual(background_shapes.recipe(args)[2], expected)

    async def test_sew_many_sheets(self):
        from tests.test_sew_plan776 import box, translated
        nets = []
        for i in range(5):
            sides = translated(box(), [20*i, 0, 0])["sheets"]
            nets.extend(sides[j] for j in (0,1,2,4))
            if i == 0:
                nets.append(sides[5])
            if i == 4:
                nets.append(sides[3])
        result = await self.call(dict(sew=dict(sheets=nets, tolerance_mm=.001)))
        self.assertEqual(result["sheet_count"], 22)
        self.assertAlmostEqual(result["estimated_mm3"], 6000)

    def test_sew_strict_mode_and_backend_rejection(self):
        from unittest.mock import patch
        from tests.test_sew_plan776 import box
        spec = box()
        spec.pop("expected_mm3")
        for request in (dict(sew=spec, uv=[[0, 0]]), dict(sew=dict(spec, expected_mm3=1200)),
                        dict(sew=dict(spec, tolerance_mm=True)), dict(sew=dict(spec, sheets=[sheet()]*33)),
                        dict(sew=dict(spec, sheets=spec["sheets"][:-1])), dict(sew={})):
            with self.subTest(request=request), self.assertRaises(ValueError):
                tools.nxak_check_surface(request)
        with patch("background_shapes.recipe", side_effect=ValueError("worker limit")):
            with self.assertRaisesRegex(ValueError, "worker limit"):
                tools.nxak_check_surface(dict(sew=spec))

    @staticmethod
    def _subdivided_box(count=2):
        from tests.test_sew_plan776 import box
        nets = []
        for sheet_data in box()["sheets"]:
            a, b = sheet_data["poles"][0]
            c = sheet_data["poles"][1][0]
            # Greville abscissae for uniform, clamped quadratic splines.
            stations = [0]+[(i+.5)/count for i in range(count)]+[1]
            poles = [[[x+(y-x)*u+(z-x)*v for x,y,z in zip(a,b,c)]
                      for u in stations] for v in stations]
            nets.append(dict(degree_u=2, degree_v=2, poles=poles))
        return dict(sheets=nets, tolerance_mm=.001, split_spans=True)

    async def test_sew_split_rational_uv_spans(self):
        from copy import deepcopy
        import surface776
        spec = self._subdivided_box()
        top = spec["sheets"][1]
        top["weights"] = [[1.]*4 for _ in range(4)]
        top["weights"][1][2] = 1.25
        top["poles"][1][2][2] += 1.
        before = deepcopy(spec)
        result = await self.call(dict(sew=spec))
        self.assertEqual(spec, before)
        self.assertTrue(result["split_spans"])
        self.assertEqual((result["source_sheet_count"], result["sheet_count"]), (6,24))
        self.assertAlmostEqual(result["estimated_mm3"], result["source_estimated_mm3"], places=8)
        self.assertGreater(result["estimated_mm3"], 1200.)
        args = result["submit_arguments"]["params"]
        self.assertEqual(set(args), {"sheets", "tolerance_mm", "expected_mm3"})
        self.assertEqual(args["expected_mm3"], result["estimated_mm3"])
        for i, cell in enumerate(args["sheets"][4:8]):
            self.assertEqual([len(row) for row in cell["poles"]], [3,3,3])
            u, v = .23, .61
            xyz = surface776.point(cell, u, v)
            want = surface776.point(top, (u+i%2)/2, (v+i//2)/2)
            for value, expected in zip(xyz, want):
                self.assertAlmostEqual(value, expected, places=9)

    def test_sew_split_t_junction_and_limits(self):
        from tests.test_sew_plan776 import box
        spec = self._subdivided_box()
        spec["sheets"][1] = box()["sheets"][1]
        self.assertEqual(tools.nxak_check_surface(dict(sew=dict(spec, split_spans=False)))["sheet_count"], 6)
        with self.assertRaisesRegex(ValueError, "mate"):
            tools.nxak_check_surface(dict(sew=spec))
        with self.assertRaisesRegex(ValueError, "32 sheets"):
            tools.nxak_check_surface(dict(sew=self._subdivided_box(4)))
        for flag in (1, "true", None):
            with self.assertRaises(ValueError):
                tools.nxak_check_surface(dict(sew=dict(spec, split_spans=flag)))

    def test_sew_split_rejects_drift(self):
        from unittest.mock import patch
        import trim776
        spec = self._subdivided_box()
        with patch("sew_plan776.estimate_volume", side_effect=[1200., 1201.]):
            with self.assertRaisesRegex(ValueError, "volume mismatch"):
                tools.nxak_check_surface(dict(sew=spec))
        original = trim776._net

        def shifted(params):
            cell = original(params)
            cell["poles"][1][1][2] += .01
            return cell

        with patch("trim776._net", side_effect=shifted):
            with self.assertRaisesRegex(ValueError, "changed surface"):
                tools.nxak_check_surface(dict(sew=spec))
