"""Cross-check material, feature locations and design limits of the 07.70 samples."""

import json
import math
from pathlib import Path
from unittest import TestCase

import background_batch as batch
import background_shapes
import family70


SOURCE = Path(__file__).resolve().parents[1] / "examples/complex-parts702.json"


def net_volume(steps):
    # Each addition in these samples shares only a planar face, and the
    # entire volume of every tool is removed, including the lateral ports.
    total = 0
    for step in steps:
        p = step["params"]
        if step["op"] == "box":
            volume = p["l"] * p["w"] * p["h"]
        elif step["op"] in ("hole", "cylinder"):
            volume = math.pi * (p["d"] / 2)**2 * p["h"]
        else:
            raise AssertionError("unexpected step")
        if step["op"] == "hole" or step["mode"] == "subtract":
            volume = -volume
        total += volume
    return total


class ComplexParts(TestCase):
    def setUp(self):
        self.bearing, self.housing = batch.read_input(SOURCE)

    def build(self, part, target, **changes):
        request, = json.loads(family70.family(part, [changes]))
        plan, cuts, expected = background_shapes.recipe(request)
        self.assertEqual(plan["op"], "compound")
        self.assertEqual(cuts, [])
        self.assertAlmostEqual(expected, target)
        self.assertAlmostEqual(net_volume(plan["steps"]), target)
        return plan["steps"]

    def test_bearing(self):
        target = (120*60 - 4*math.pi*5**2)*12 + (64**2 - math.pi*16**2)*32
        steps = self.build(self.bearing, target + 10*math.pi*(27**2 - 16**2))
        self.assertEqual(len(steps), 9)
        self.assertEqual(steps[4]["params"]["origin"], [60, 9, 44])
        self.assertEqual(steps[4]["params"]["h"], 42)
        self.assertEqual(steps[4]["params"]["dir"], [0, 1, 0])
        self.assertTrue(all(s["through"] for s in steps[5:]))

    def test_bearing_recenter_and_extend(self):
        target = (144*80 - 4*math.pi*6**2)*14 + (72**2 - math.pi*19**2)*36
        steps = self.build(self.bearing, target + 14*math.pi*(30**2 - 19**2),
                           length=144, width=80, foot=14, span=72, web=36,
                           collar=7, boss=60, bore=38, bolt=12)
        body, front, rear, bore = [step["params"] for step in steps[1:5]]
        self.assertEqual(body["origin"], [36, 22, 14])
        self.assertEqual(front["origin"], [72, 15, 50])
        self.assertEqual(rear["origin"], [72, 58, 50])
        self.assertEqual(bore["origin"], front["origin"])
        self.assertEqual(bore["h"] + bore["origin"][1], rear["origin"][1] + rear["h"])
        self.assertEqual(steps[-1]["params"]["origin"], [132, 68, 14])

    def test_open_housing(self):
        target = (160*100 - 4*math.pi*5**2)*8 + (120*90 - 108*78)*54
        steps = self.build(self.housing, target - math.pi*(4*1.5**2*10 + 9**2*6))
        self.assertEqual(len(steps), 12)
        self.assertEqual(steps[2]["mode"], "subtract")
        self.assertEqual(steps[2]["params"]["origin"], [26, 11, 8])
        self.assertEqual(steps[3]["params"]["dir"], [1, 0, 0])
        self.assertEqual([s["through"] for s in steps[4:]], [True]*4 + [False]*4)

    def test_housing_resize_and_pilot_spacing(self):
        target = (180*120 - 4*math.pi*4**2)*10 + (140*110 - 124*94)*60
        steps = self.build(self.housing, target - math.pi*(4*2**2*14 + 11**2*8),
                           length=140, width=110, height=60, floor=10, wall=8,
                           bolt=8, pilot=4, depth=14, port=22)
        p = [s["params"] for s in steps]
        self.assertEqual(p[2]["origin"], [28, 13, 10])
        self.assertEqual(p[3]["origin"], [20, 60, 40])
        self.assertEqual(p[3]["h"], 8)
        self.assertEqual(p[7]["origin"], [170, 108, 10])
        self.assertEqual(p[8]["origin"], [24, 9, 70])
        self.assertEqual(p[11]["origin"], [156, 111, 70])

    def test_reject_overlaps_and_breakouts(self):
        for part, edits in (
            (self.bearing, [{"length": 104}, {"collar": 15}, {"boss": 64},
                            {"bore": 52}, {"bolt": 24}]),
            (self.housing, [{"wall": 36}, {"pilot": 6}, {"depth": 54},
                            {"port": 52}, {"height": 16}, {"bolt": 20}]),
        ):
            for row in edits:
                with self.subTest(changes=row), self.assertRaisesRegex(ValueError, "constraint"):
                    family70.family(part, [{}, row])
