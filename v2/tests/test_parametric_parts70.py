"""Independent dimensions and design volumes for the three 07.70 templates."""

from copy import deepcopy
import json
import math
from pathlib import Path
from unittest import TestCase

import background_shapes
import parametric70


PARTS = Path(__file__).resolve().parents[1] / "examples" / "parametric-parts.json"


def material(steps):
    # These particular examples only join solids on common faces, and cut
    # cylinders of exactly the material depth. This is not a general CSG rule.
    volume = 0
    for step in steps:
        p = step["params"]
        if step["op"] == "box":
            volume += p["l"] * p["w"] * p["h"]
        elif step["op"] in ("hole", "cylinder"):
            sign = -1 if step["op"] == "hole" or step["mode"] == "subtract" else 1
            volume += sign * math.pi * (p["d"] / 2)**2 * p["h"]
        else:
            raise AssertionError(step["op"])
    return volume


class ParametricParts(TestCase):
    def setUp(self):
        self.parts = json.loads(PARTS.read_bytes())

    def build(self, index, expected, **changes):
        data = deepcopy(self.parts[index])
        self.assertEqual(data["shape"], "parametric")
        data["params"]["variables"].update(changes)
        job, cuts, volume = background_shapes.recipe(data)
        self.assertEqual(job["op"], "compound")
        self.assertFalse(cuts)
        self.assertAlmostEqual(volume, expected)
        self.assertAlmostEqual(material(job["steps"]), expected)
        return [s["params"] for s in job["steps"]]

    def test_default_dimensions(self):
        self.assertEqual(len(self.parts), 3)
        seat = self.build(0, 100*60*10 + 80*8*36 + 2*6*11*20 - math.pi*(2*6**2*8 + 4*4**2*10))
        self.assertEqual([s["origin"] for s in seat[4:6]], [[35, 26, 28], [65, 26, 28]])
        flange = self.build(1, math.pi*((50**2 - 10**2 - 6*4**2)*12
                                       + (24**2 - 10**2)*10 + (24**2 - 16**2)*6))
        self.assertEqual(len(flange[4:]), 6)
        shaft = self.build(2, math.pi*((25**2 - 4*2.5**2)*8 + 15**2*52
                                      + 12**2*8 + 10**2*20 - 4**2*88))
        self.assertEqual(len(shaft), 12)

    def test_ribs_bores_and_mounting_grid_follow_base(self):
        expected = 120*60*14 + 100*10*40 + 2*6*11*20 - math.pi*(2*5**2*10 + 4*3**2*14)
        seat = self.build(0, expected, length=120, base=14, wall=10, rise=40, bore=10, bolt=6)
        self.assertEqual(seat[3]["origin"], [93, 15, 14])
        self.assertEqual(seat[5]["origin"], [85, 26, 34])
        self.assertEqual(seat[-1]["origin"], [110, 50, 14])

    def test_counterbore_and_bolt_centers(self):
        expected = math.pi*((56**2 - 10**2 - 6*4**2)*12 + (24**2 - 10**2)*10 + (24**2 - 16**2)*6)
        self.build(1, expected, od=112)
        expected = math.pi*((56**2 - 9**2 - 6*5**2)*12 + (24**2 - 9**2)*12 + (24**2 - 15**2)*8)
        flange = self.build(1, expected, od=112, rise=20, recess=30, depth=8, bore=18, pcd=80, bolt=10)
        self.assertEqual(flange[3]["origin"], [0, 0, 24])
        self.assertEqual(flange[3]["h"], 24)
        for p in flange[4:]:
            self.assertAlmostEqual(math.hypot(*p["origin"][:2]), 40)

    def test_axial_segments_are_contiguous(self):
        expected = math.pi*((25**2 - 4*3**2)*8 + 15**2*48 + 11**2*12 + 10**2*25 - 5**2*93)
        shaft = self.build(2, expected, root=11, groove=6, tip=25, bore=10, bolt=6)
        x = 0
        for p in shaft[:7]:
            self.assertEqual(p["origin"], [x, 0, 0])
            self.assertEqual(p["dir"], [1, 0, 0])
            x += p["h"]
        self.assertEqual(x, 93)
        self.assertEqual(shaft[7]["h"], x)

    def test_out_of_range_dimensions(self):
        for index, key, value in ((0, "length", 70), (0, "bore", 18), (1, "pcd", 54),
                                  (1, "depth", 16), (1, "bolt", 26), (2, "groove", 20),
                                  (2, "root", 4), (2, "bore", 20)):
            with self.subTest(index=index, key=key):
                p = self.parts[index]["params"]
                modified = dict(p, variables={**p["variables"], key: value})
                with self.assertRaisesRegex(ValueError, "constraint"):
                    parametric70.expand(modified)
