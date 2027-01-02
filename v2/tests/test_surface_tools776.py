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
