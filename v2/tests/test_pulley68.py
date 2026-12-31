"""Reviewed X-axis pulley, geometry constraints and per-cut verification."""
import json
import math
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch

from mcp.server.fastmcp.exceptions import ToolError

import production
import release_mcp
import serve
import task_journal as tasks
import workbuddy_pulley663 as pulley

BASE = dict(pitch_d=140, bore=42, grooves=7, angle=34, hub_d=90, hub_w=150, key_w=12, key_h=4.3)
LIGHT = dict(light_holes=6, light_r=53, light_d=8)
PARAMS = {**BASE, **LIGHT}
VOLUME = 1766591.20434614
REMOVED = math.pi * 16 * 139


class Pulley(unittest.IsolatedAsyncioTestCase):
    async def test_review(self):
        home = Path(self.enterContext(TemporaryDirectory())).resolve()
        self.enterContext(patch.object(Path, "home", return_value=home))
        menu = serve.StrictMenu("pulley68")
        menu.expected = serve.installation_id(home)
        session = release_mcp.FileSession(menu.expected, "sample.prt",
                                          tasks.file_binding(dict(op="save", path="sample.prt")))
        session.work_id = [12, "34"]
        pulley.register(menu, home, session)
        for bad in (dict(light_holes=0), dict(light_holes=1), dict(light_holes=33),
                    dict(light_holes=True), dict(light_r="53"), dict(light_d=0),
                    dict(light_r=49.1), dict(light_r=57.4), dict(light_d=17),
                    dict(light_holes=32, light_d=11), dict(filename="part.prt")):
            with self.subTest(bad=bad), self.assertRaises((ValueError, ToolError)):
                await menu.call_tool("nx_vpulley", {**PARAMS, **bad})
            self.assertFalse(tasks.ticket().exists())
        _, result = await menu.call_tool("nx_vpulley", PARAMS)
        self.assertEqual(result["state"], "pending_manual_review")
        self.assertFalse(result["model_modified"])
        job = json.loads(tasks.ticket().read_bytes())["job"]
        self.assertEqual(job["params"], PARAMS)
        self.assertEqual(job["kind"], "keyed_pulley")
        self.assertAlmostEqual(result["expected_volumes_mm3"][0], VOLUME - 6*REMOVED)

    def test_raw_job(self):
        for bad in (dict(BASE, light_holes=2), dict(BASE, light_d=8),
                    dict(PARAMS, light_holes=3.0), dict(PARAMS, light_d=float("nan")),
                    dict(PARAMS, light_r=True), dict(PARAMS, light_holes=0)):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                production.keyed_profile(bad)
        for count in (2, 6, 32):
            for span in (139, 150):
                plain = dict(BASE, hub_w=span)
                blank = production.keyed_profile(plain)[1]
                actual = production.keyed_profile({**plain, **LIGHT, "light_holes": count})[1]
                self.assertAlmostEqual(blank - actual, count*REMOVED)

    def run_cuts(self, fault=None):
        ops = Mock()
        bodies = {}
        ops.bodies.side_effect = lambda part: bodies.copy()
        created = []

        def turn(*args):
            bodies["wheel"] = "wheel"

        def create(nx, part, kind, params):
            bodies["tool"] = "tool"
            if kind == "cylinder":
                self.assertEqual(params["dir"], [1, 0, 0])
                self.assertEqual(params["h"], 141)
                self.assertEqual(params["d"], 8)
                created.append(params["origin"])

        def combine(nx, part, target, tool, mode):
            self.assertEqual((target, tool, mode), ("wheel", "tool", "subtract"))
            del bodies[tool]

        def measure(uf, body):
            i = len(created)
            row = dict(volume_mm3=VOLUME-i*REMOVED, area_mm2=100000+i*math.pi*8*135,
                       face_count=50+i, edge_count=100+2*i)
            if fault and i == 3:
                row[fault] -= 1
            return row

        ops.create.side_effect = create
        ops.combine.side_effect = combine
        ops.measure.side_effect = measure
        with patch.object(production, "revolve_polygon", side_effect=turn):
            production.keyed_turn(ops, None, None, None, PARAMS)
        return created

    def test_orientation(self):
        pts = self.run_cuts()
        self.assertEqual(len(pts), 6)
        self.assertEqual(pts[0], [-70.5, 53, 0])
        self.assertAlmostEqual(pts[1][1], 26.5)
        self.assertAlmostEqual(pts[1][2], 53*math.sqrt(3)/2)
        for x, y, z in pts:
            self.assertEqual(x, -70.5)
            self.assertAlmostEqual(math.hypot(y, z), 53)

    def test_interrupt_on_bad_cut(self):
        for fault in ("volume_mm3", "area_mm2", "face_count", "edge_count"):
            with self.subTest(fault=fault), self.assertRaisesRegex(RuntimeError, "isolated axial"):
                self.run_cuts(fault)
