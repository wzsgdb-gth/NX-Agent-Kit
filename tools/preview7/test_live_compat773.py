# SPDX-License-Identifier: LicenseRef-NXAK-Personal-1.1
"""Exercise every V1 gap over real stdio. No NX, project, client file or listener required."""
import asyncio
from contextlib import asynccontextmanager
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

V2 = Path(__file__).resolve().parents[2] / "v2"
sys.path.insert(0, str(V2))
import core_migration
import migration_schema


class AdapterTransport(unittest.IsolatedAsyncioTestCase):
    @asynccontextmanager
    async def connect(self, kind, count):
        role = "legacy_" + kind + "773"
        with TemporaryDirectory() as tmp, open(os.devnull, "w") as err:
            entry = StdioServerParameters(command=sys.executable,
                args=["-I", "-B", str(V2 / "serve.py"), role, "--root", tmp])
            async with stdio_client(entry, errlog=err) as io, ClientSession(*io) as session:
                await session.initialize()
                tools = (await session.list_tools()).tools
                old = core_migration.read_catalog(V2.parent / "docs/tools.json")[0]
                matched = set()
                for tool in tools:
                    if tool.name == "nxak_control_bind_preview":
                        continue
                    self.assertTrue(migration_schema.compare(old[tool.name], tool.inputSchema)["equal"])
                    matched.add(tool.name)
                self.assertEqual(len(matched), count)
                called = set()

                async def call(name, /, *, reject=False, **fields):
                    name = "nx_" + name
                    result = await asyncio.wait_for(session.call_tool(name, fields), timeout=15)
                    called.add(name)
                    self.assertEqual(bool(result.isError), reject, name)
                    return result.structuredContent

                yield call
                self.assertEqual(called, matched)

    async def test_drawing_plans_without_listener(self):
        async with self.connect("drawing", 7) as call:
            # A named projection must never touch an active UG session.
            items = {"create_projected_view": dict(x=10, y=20, name="check"),
                     "create_dimension": {}, "create_diameter_dimension": {},
                     "create_radius_dimension": {}, "create_roughness": {},
                     "create_title_block": {}, "delete_annotation": dict(annotation_id="note:0")}
            for action, args in items.items():
                result = await call(action, **args)
                self.assertEqual(result["state"], "needs_review")
                self.assertFalse(result["submitted"] or result["model_modified"])

    async def test_motion_local_preview(self):
        async with self.connect("motion", 5) as call:
            await call("motion_setup")
            await call("motion_link", bodies=["1"], fixed=True)
            await call("motion_link", bodies=["2"])
            await call("motion_joint", joint_type="slider", axis=[0, 0, 1])
            await call("motion_driver", value="8")
            result = await call("motion_solve")
            self.assertFalse(result["nx_executed"] or result["solved"])
            pose, = result["static_transforms"].values()
            self.assertEqual(pose["translation_mm"], [0, 0, 8])

    async def test_no_script_or_unbound_undo(self):
        async with self.connect("control", 6) as call:
            for action in ("script_execute", "exec", "gui_script"):
                row = await call(action, code="sphere(d=6,center=[0,0,0])")
                self.assertEqual(row["state"], "review_only")
                self.assertFalse(row["executed"])
            result = await call("batch", ops=[dict(op="sphere", params=dict(d=6, center=[0,0,0]))])
            self.assertFalse(result["submitted"])
            await call("undo", reject=True)
            await call("legacy_undo", reject=True)
