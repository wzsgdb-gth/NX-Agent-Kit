# SPDX-License-Identifier: LicenseRef-NXAK-Personal-1.1
"""Exercise actual MCP serialization and offline draft-to-background handoff."""

import asyncio
import math
import os
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

import model_extensions773 as menus
import serve


class ExtensionTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.draft = serve.create("draft773", None, None)
        self.check = serve.create("preflight773", None, None)

    async def call(self, name, **arguments):
        server = self.draft if name.startswith("draft") else self.check
        _, result = await server.call_tool("nxak_" + name, arguments)
        return result

    async def new(self):
        return (await self.call("draft_create"))["sketch_id"]

    async def test_preflight_routes_expanded_operations_without_detecting_nx(self):
        polygon = [[0, 0], [10, 0], [10, 10], [0, 10]]
        prism = dict(op="prism", origin=[0, 0, 0], u=[1, 0, 0], normal=[0, 0, 1],
                     vertices=polygon, distance=9)
        top = dict(prism, mode="unite", origin=[0, 0, 9], distance=1)
        section = dict(op="section_prism", axis="Z", lo=0, hi=10, vertices=polygon)
        params = dict(steps=[prism, top], expected_mm3=1000)
        with patch("runtime774.detect", side_effect=AssertionError("preflight must stay offline")):
            for shape, spec in [("compound", params), ("parametric", dict(
                    params, variables={"h": 9}, steps=[dict(prism, distance="$h"), top]))]:
                result = await self.call("check_model", shape=shape, params=spec)
                self.assertEqual(result["required_engine"], "csharp")
                self.assertEqual(result["engine_operations"], ["prism"])
                self.assertTrue(result["csharp_recipe_supported"])
                self.assertFalse(result["execution_verified"])
            with patch("csharp774.validate", side_effect=ValueError("missing Journal")):
                blocked = await self.call("check_model", shape="compound", params=params)
                self.assertFalse(blocked["csharp_recipe_supported"])
                self.assertEqual(blocked["required_engine"], "csharp")
            for shape, spec in [("compound", dict(params, steps=[section])),
                                ("surface_patch", dict(poles=[[[0, 0, z], [3, 0, z]] for z in [0, 5]]))]:
                result = await self.call("check_model", shape=shape, params=spec)
                self.assertEqual(result["required_engine"], "python")
                self.assertEqual(result["minimum_python"], "3.7")
                self.assertTrue(result["engine_reason"].startswith("python_only_"))
                self.assertFalse(result["csharp_recipe_supported"] or result["submitted"])
                self.assertEqual(result["scope"], "recipe_only")

    async def test_allowlist_and_unplug(self):
        self.assertEqual(set(menus.MENUS), set(serve.EXTENSION_ROLES))
        self.assertFalse(set(serve.ROLES) & set(menus.MENUS))
        all_names = set()
        for role in menus.MENUS:
            app = serve.create(role, None, None)
            current = {t.name for t in await app.list_tools()}
            self.assertEqual(current, set(menus.MENUS[role]))
            if role == "draft773":
                for tool in await app.list_tools():
                    if tool.name != "nxak_draft_create":
                        key = "sketch" if tool.name in {
                            "nxak_draft_dimension", "nxak_draft_constraint", "nxak_draft_status", "nxak_draft_solve"
                        } else "sketch_id"
                        self.assertIn(key, tool.inputSchema["required"])
            self.assertFalse(current & all_names)
            all_names.update(current)
            self.assertTrue(all(k.startswith("nxak_") for k in current))
        for role in ("sketch", "runtime", "background", "adapt"):
            other = serve.create(role, None, None)
            self.assertFalse({t.name for t in await other.list_tools()} & all_names)
        serve.restrict(self.draft, ["nxak_draft_create"])
        self.assertEqual([t.name for t in await self.draft.list_tools()], ["nxak_draft_create"])
        with self.assertRaisesRegex(ValueError, "outside selection"):
            await self.call("draft_discard", sketch_id=await self.new())
        with self.assertRaisesRegex(ValueError, "unsupported argument"):
            await self.call("check_model", shape="box", params={}, submit=True)

    async def test_recipe_signatures_and_box(self):
        backend = serve.create("background", None, None)
        schema = next(t.inputSchema for t in await backend.list_tools() if t.name == "nx_background_submit")
        checking = next(t.inputSchema for t in await self.check.list_tools() if t.name == "nxak_check_model")
        self.assertEqual(schema["properties"]["shape"]["enum"], checking["properties"]["shape"]["enum"])
        dims = dict(length=20, width=12, height=5)
        data = await self.call("check_model", shape="box", params=dims)
        self.assertEqual(data["submit_arguments"], {"shape": "box", **dims})
        self.assertEqual(data["expected_mm3"], 1200)
        self.assertEqual(data["required_engine"], "auto")
        self.assertTrue(data["csharp_recipe_supported"])
        self.assertFalse(data["execution_verified"])
        hub = dict(od=60, plate=8, hub=30, rise=15, bore=12)
        managed = await self.call("check_model", shape="native_hub", params=hub)
        self.assertTrue(managed["csharp_recipe_supported"])
        sketch = await self.call("check_model", shape="native_sketch", params=dims)
        self.assertTrue(sketch["csharp_recipe_supported"])
        bearing = dict(length=120, width=60, foot=12, span=64, web=32, boss=54, bore=32, bolt=10)
        supported = await self.call("check_model", shape="native_bearing", params=bearing)
        self.assertTrue(supported["csharp_recipe_supported"])
        self.assertFalse(data["model_modified"] or data["submitted"])
        for bad in (dict(dims, d=1), dict(dims, height=True), {}, dict(dims, width=-5)):
            with self.assertRaisesRegex(Exception, "box requires|invalid dimensions"):
                await self.call("check_model", shape="box", params=bad)
        flange = dict(od=80, id=30, h=10, pcd=60, hole_d=8, count=4)
        valid = await self.call("check_model", shape="flange", params=flange)
        self.assertAlmostEqual(valid["expected_mm3"], 41186.27968856219)
        with self.assertRaisesRegex(Exception, "spacing"):
            await self.call("check_model", shape="flange", params=dict(flange, pcd=35))

    async def test_pattern_bounds_and_spacing(self):
        bounds = [-30, -30, 0, 30, 30, 8]
        params = dict(x=0, y=0, count=4, d=3, pcd=40, start_angle=0)
        check = dict(pattern="circular", bounds_mm=bounds)
        data = await self.call("check_holes", params=params, **check)
        self.assertEqual(data["holes_xy_d"][0], [20, 0, 3])
        self.assertEqual(len(data["holes_xy_d"]), 4)
        for bad in (dict(params, d=50), dict(params, pcd=2), dict(params, target="10")):
            with self.assertRaisesRegex(Exception, "bounds|overlapping|references"):
                await self.call("check_holes", params=bad, **check)
        data = await self.call("check_holes", pattern="linear", bounds_mm=bounds,
                               params=dict(x=0, y=0, count=2, d=4, dx=8, dy=0))
        self.assertEqual(data["holes_xy_d"], [[0, 0, 4], [8, 0, 4]])

    async def test_no_staging_and_no_silent_reposition(self):
        with patch("task_tools.stage", side_effect=AssertionError("unexpected write")):
            for shape, x, diameters in (("tube", 0, [12, 4]), ("cylinder", 0, [8]), (None, 3, [10])):
                key = await self.new()
                for diameter in diameters:
                    await self.call("draft_circle", sketch_id=key, center=dict(x=x, y=0), diameter=diameter)
                with self.assertRaisesRegex(Exception, "finish"):
                    await self.call("draft_plan", sketch_id=key, distance=4)
                await self.call("draft_finish", sketch_id=key)
                if shape:
                    plan = await self.call("draft_plan", sketch_id=key, distance=4)
                    self.assertEqual(plan["submit_arguments"]["shape"], shape)
                    self.assertAlmostEqual(plan["expected_mm3"], math.pi * (128 if shape == "tube" else 64))
                else:
                    with self.assertRaisesRegex(Exception, "origin"):
                        await self.call("draft_plan", sketch_id=key, distance=4)
                self.assertTrue((await self.call("draft_discard", sketch_id=key))["discarded"])
            key = await self.new()
            await self.call("draft_arc", sketch_id=key, center=dict(x=2, y=0),
                            radius=4, start_angle=0, end_angle=90, closure="sector")
            await self.call("draft_finish", sketch_id=key)
            plan = await self.call("draft_plan", sketch_id=key, distance=4)
            self.assertEqual(plan["submit_arguments"]["shape"], "arc_extrude")
            self.assertAlmostEqual(plan["expected_mm3"], 16 * math.pi)

    async def test_stdio_sketch_to_background_request(self):
        params = StdioServerParameters(command=sys.executable, args=["-I", "-B", str(Path(serve.__file__).resolve()), "draft773"])
        with open(os.devnull, "w") as err:
            async with (asyncio.timeout(30), stdio_client(params, errlog=err) as streams,
                        ClientSession(*streams) as client):
                await client.initialize()
                async def invoke(name, **kwargs):
                    result = await client.call_tool("nxak_draft_" + name, kwargs)
                    self.assertFalse(result.isError, result.content)
                    return result.structuredContent

                key = (await invoke("create"))["sketch_id"]
                await invoke("rectangle", sketch_id=key, corner1=dict(x=0, y=0), corner2=dict(x=16, y=12))
                await invoke("dimension", sketch=key, kind="horizontal", ref1=0, value=20)
                await invoke("solve", sketch=key)
                await invoke("circle", sketch_id=key, center=dict(x=8, y=6), diameter=4)
                await invoke("finish", sketch_id=key)
                plan = await invoke("plan", sketch_id=key, distance=5)
                self.assertAlmostEqual(plan["expected_mm3"], 1200 - 20 * math.pi)
                payload = plan["submit_arguments"]
                self.assertEqual(payload["shape"], "extrude")
                self.assertEqual(payload["params"]["holes"], [[8, 6, 4]])
                self.assertEqual(plan, await self.call("check_model", **payload))
                await invoke("discard", sketch_id=key)
                self.assertTrue((await client.call_tool("nx_extrude", {})).isError)
