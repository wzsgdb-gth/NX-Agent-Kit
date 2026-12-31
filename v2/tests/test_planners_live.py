"""Wire-level regression of the packaged V2 planners, without a legacy checkout."""
from contextlib import asynccontextmanager
from datetime import timedelta
import math
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client


V2 = Path(__file__).resolve().parents[1]
SORTING = "nx_sorting_cycle_plan"
ROLLER = "nx_roller_conveyor_plan"


class PlannersLive(unittest.IsolatedAsyncioTestCase):
    @asynccontextmanager
    async def session(self, only=None):
        args = ["-I", "-B", str(V2 / "planners.py"), "serve"]
        if only:
            args.extend(["--only", only])
        with TemporaryDirectory() as tmp:
            params = StdioServerParameters(
                command=sys.executable, args=args, cwd=tmp,
                env={"NXAK_V1_ROOT": str(Path(tmp) / "no-legacy-checkout")},
            )
            async with stdio_client(params) as (reader, writer):
                async with ClientSession(reader, writer, read_timeout_seconds=timedelta(seconds=30)) as client:
                    await client.initialize()
                    tools = (await client.list_tools()).tools
                    self.assertCountEqual([t.name for t in tools], [only] if only else [SORTING, ROLLER])
                    for tool in tools:
                        count = "package_count" if tool.name == SORTING else "sample_count"
                        spec = tool.inputSchema["properties"][count]
                        self.assertEqual(spec["maximum"], 1000)
                        self.assertEqual(spec["minimum"], 1 if tool.name == SORTING else 2)
                        self.assertEqual(spec["default"], 5)
                        self.assertFalse(tool.inputSchema["additionalProperties"])
                    yield client

    async def success(self, client, name, **arguments):
        reply = await client.call_tool(name, arguments)
        self.assertFalse(reply.isError, str(reply.content)[:240])
        self.assertIsInstance(reply.structuredContent, dict)
        if reply.meta and "nxak/engine" in reply.meta:
            self.assertEqual(reply.meta["nxak/engine"], "v2")
        return reply.structuredContent

    async def denied(self, client, name, **arguments):
        reply = await client.call_tool(name, arguments)
        self.assertTrue(reply.isError, name)
        self.assertIsNone(reply.structuredContent)

    async def test_snapshot_transport(self):
        # Exercise the optional transport without an NX installation. Only the
        # initial capture is simulated. Each query rechecks the actual file.
        bootstrap = """
import asyncio, sys
from pathlib import Path
sys.path.insert(0, sys.argv[1])
import measure
def capture(root, part, sha):
    body = dict(tag="15", name="sample", solid=True, faces=6, edges=12,
                volume_mm3=10.0, area_mm2=30.0, mass_kg=0.1)
    return dict(version="test"), measure._snapshot(part), dict(count=1, bodies=[body])
measure.capture = capture
asyncio.run(measure.serve(None, Path(sys.argv[2]), None))
"""
        with TemporaryDirectory() as tmp:
            part = Path(tmp).resolve() / "sample.prt"
            part.write_bytes(b"synthetic part")
            params = StdioServerParameters(command=sys.executable, cwd=tmp,
                args=["-I", "-B", "-c", bootstrap, str(V2), str(part)])
            async with stdio_client(params) as (reader, writer):
                async with ClientSession(reader, writer, read_timeout_seconds=timedelta(seconds=30)) as client:
                    await client.initialize()
                    tool, = (await client.list_tools()).tools
                    self.assertEqual(tool.name, "nx_measure")
                    self.assertEqual(tool.inputSchema["properties"]["tags"]["maxItems"], 32)
                    for args in ({}, {"tags": None}, {"tags": ["15"]}):
                        result = await self.success(client, tool.name, **args)
                        self.assertEqual(result["count"], 1)
                    for tags in (["15", "15"], ["16"], [15]):
                        await self.denied(client, tool.name, tags=tags)
                    part.write_bytes(b"changed part")
                    await self.denied(client, tool.name)

    async def test_dual_session(self):
        async with self.session() as client:
            first = await self.success(client, SORTING, package_count=1000)
            self.assertIs(first["physical_sorting_verified"], False)
            self.assertIs(first["timing_feasible"], True)
            self.assertEqual(first["warnings"], [])
            self.assertAlmostEqual(first["sensor_lead_margin_s"], 1.85)
            self.assertAlmostEqual(first["recovery_margin_s"], 0.25)
            self.assertEqual(len(first["schedule"]), 1000)
            for i, step in enumerate(first["schedule"]):
                self.assertEqual(step["package"], i + 1)
                self.assertAlmostEqual(step["sensor_front_time_s"], i)
                self.assertAlmostEqual(step["command_time_s"], i + 1.85)
                self.assertAlmostEqual(step["full_extension_time_s"], i + 2.2)
                self.assertAlmostEqual(step["home_time_s"], i + 2.6)

            motion = dict(surface_speed_mm_s=-250, transmission="crossed_belt", sample_count=1000)
            roller = await self.success(client, ROLLER, **motion)
            self.assertIs(roller["physical_conveying_verified"], False)
            self.assertAlmostEqual(roller["roller_rpm"], -300/math.pi)
            self.assertAlmostEqual(roller["motor_rpm"], 3000/math.pi)
            self.assertEqual(len(roller["samples"]), 1000)
            self.assertEqual(roller["samples"][-1]["package_x_mm"], -500)

            for name, args in (
                (SORTING, {"package_count": 1001}),
                (SORTING, {"belt_speed_mm_s": 0}),
                (SORTING, {"hold_s": True}),
                (ROLLER, {"sample_count": 1}),
                (ROLLER, {"transmission": "direct"}),
                (ROLLER, {"roller_diameter_mm": False}),
                ("nx_unknown_plan", {}),
            ):
                await self.denied(client, name, **args)

            self.assertEqual(await self.success(client, SORTING, package_count=1000), first)
            self.assertEqual(await self.success(client, ROLLER, **motion), roller)

    async def test_only_sorting_and_independent_margins(self):
        async with self.session(only=SORTING) as client:
            await self.denied(client, ROLLER)
            await self.denied(client, "nx_unknown_plan")
            for distance, gap, lead, recovery in (
                (0, 300, -0.15, 0.25),
                (1000, 0, 1.85, -0.35),
                (0, 0, -0.15, -0.35),
            ):
                result = await self.success(client, SORTING, sensor_distance_mm=distance, gap_mm=gap)
                self.assertAlmostEqual(result["sensor_lead_margin_s"], lead)
                self.assertAlmostEqual(result["recovery_margin_s"], recovery)
                self.assertIs(result["timing_feasible"], False)
                self.assertEqual(len(result["warnings"]), int(lead < 0) + int(recovery < 0))
            boundary = await self.success(client, SORTING, stroke_mm=125, sensor_distance_mm=25,
                                          gap_mm=50, latency_s=0, hold_s=0)
            self.assertEqual(boundary["sensor_lead_margin_s"], 0)
            self.assertEqual(boundary["recovery_margin_s"], 0)
            self.assertIs(boundary["timing_feasible"], True)
            self.assertEqual(boundary["warnings"], [])


if __name__ == "__main__":
    unittest.main()
