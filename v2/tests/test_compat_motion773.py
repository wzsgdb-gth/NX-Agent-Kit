# SPDX-License-Identifier: LicenseRef-NXAK-Personal-1.1
"""Compatibility means matching V1 inputs, never claiming a native simulation."""
import json
from pathlib import Path
from unittest import IsolatedAsyncioTestCase

from mcp.server.fastmcp.exceptions import ToolError

import compat_motion773
import migration_schema
import serve


class LegacyMotion(IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.server = serve.StrictMenu("motion_test")
        compat_motion773.register(self.server)

    async def call(self, action, **args):
        _, reply = await self.server.call_tool("nx_motion_" + action, args)
        for field in ("nx_executed", "model_modified", "solver_returned", "solved", "result_verified"):
            self.assertIs(reply[field], False)
        return reply

    async def tree(self):
        study = await self.call("setup")
        await self.call("link", bodies=["1"], fixed=True)
        await self.call("link", bodies=["2"], name="arm")
        await self.call("joint")
        return study["study"]

    async def test_exact_v1_schema(self):
        actual = {tool.name: tool.inputSchema for tool in await self.server.list_tools()}
        self.assertEqual(set(actual), {"nx_motion_" + x for x in ("setup", "link", "joint", "driver", "solve")})
        source = Path(__file__).resolve().parents[2] / "docs/tools.json"
        if source.exists():
            old = {r["name"]: r["inputSchema"] for r in json.loads(source.read_bytes())}
            for key, schema in actual.items():
                self.assertTrue(migration_schema.compare(old[key], schema)["equal"], key)
        with self.assertRaises(ValueError):
            await self.call("setup", reset=True)

    async def test_chain_static_only(self):
        await self.tree()
        await self.call("link", bodies=["3", "4"], name="slide")
        row = await self.call("joint", joint_type="slider", link1="arm", link2="3", axis=[2, 0, 0])
        self.assertEqual((await self.call("driver", value="90"))["unit"], "deg")
        self.assertEqual((await self.call("driver", joint=row["joint"], value="3"))["unit"], "mm")
        result = await self.call("solve")
        self.assertEqual(result["requested_analysis"], "dynamic")
        self.assertEqual(result["executed_steps"], 0)
        self.assertEqual(result["result_files"], [])
        pose = result["static_transforms"]["slide"]
        self.assertAlmostEqual(pose["translation_mm"][0], 0)
        self.assertAlmostEqual(pose["translation_mm"][1], 3)
        self.assertAlmostEqual(pose["transformed_xyz_axes"][0][1], 1)
        # Legacy steps describe the native request, never the constant displacement.
        other = await self.call("solve", steps=5, analysis_type="kinematic")
        self.assertEqual(result["static_transforms"], other["static_transforms"])

    async def test_no_implicit_selection_or_driver_interpretation(self):
        with self.assertRaises(ToolError):
            await self.call("link", fixed=True, bodies=["1"])
        await self.call("setup")
        for options in ({}, {"all_bodies": True}, {"bodies": ["2"], "name": "ground"},
                        {"bodies": ["2"], "name": "5"}, {"bodies": ["abc"]}):
            with self.assertRaises(ToolError):
                await self.call("link", fixed=True, **options)
        await self.tree()
        for method, args in [
            ("driver", dict(value="time*12")), ("driver", dict(value="nan")),
            ("driver", dict(joint="2")), ("driver", dict(value="1e300")),
            ("joint", dict(joint_type="screw")), ("link", dict(bodies=["2"])),
            ("solve", {}), ("solve", dict(steps=0)), ("solve", dict(steps=True)),
            ("solve", dict(analysis_type="invalid")), ("solve", dict(solution_type="transient")),
        ]:
            with self.assertRaises(ToolError):
                await self.call(method, **args)
        row = await self.call("driver")
        self.assertEqual(row["displacement"], 360)
        self.assertEqual((await self.call("solve"))["requested_steps"], 100)

    async def test_replacement_and_process_isolation(self):
        previous = await self.tree()
        other = serve.StrictMenu("second")
        compat_motion773.register(other)
        with self.assertRaises(ToolError):
            await other.call_tool("nx_motion_driver", {})
        self.assertEqual((await self.call("driver"))["study"], previous)
        current = await self.call("setup")
        self.assertNotEqual(current["study"], previous)
        self.assertEqual((current["links"], current["joints"], current["drivers"]), (0, 0, 0))
        with self.assertRaises(ToolError):
            await self.call("driver")
