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
