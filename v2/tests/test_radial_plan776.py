# SPDX-License-Identifier: LicenseRef-NXAK-Personal-1.1
"""Synthetic tool positions only, no NX or production drawings."""
import math
import unittest

from radial_plan776 import compile_groups


def fixture():
    steps = [dict(op="cylinder", origin=[3, -1, 0], d=40, h=6)]
    for x in (13, -7):
        steps.append(dict(op="cylinder", mode="subtract", origin=[x, -1, 7],
                          dir=[0, 0, -3], d=4, h=8))
    for s in (1, -1):
        steps.append(dict(op="section_prism", axis="Z", mode="subtract", lo=-1, hi=7,
                          vertices=[[3+s*x, y-1] for x, y in
                                    ((15, -10), (22, -10), (22, 10), (15, 10))]))
    groups = [dict(id=kind, kind=kind, center=[3, -1], diameter=d, phase_deg=0,
                   tolerance_mm=.05, estimated=False, members=members)
              for kind, d, members in (("bore", 20, [2, 3]), ("flat", 30, [4, 5]))]
    return steps, groups


class RadialPlan(unittest.TestCase):
    def test_both_kinds_and_downward_axis(self):
        steps, groups = fixture()
        steps[1]["origin"][0] += .04
        rows = compile_groups(steps, groups)
        self.assertEqual([r["index"] for r in rows], [2, 3, 4, 5])
        self.assertEqual(rows[0]["radius"], 2)
        self.assertEqual(rows[0]["nominal"], [13, -1])
        self.assertEqual(rows[0]["point"], [13.04, -1])
        self.assertEqual(rows[2]["point"], [18, -1])
        self.assertEqual(rows[3]["point"], [-12, -1])
        self.assertNotIn("radius", rows[3])
        for r in rows:
            self.assertEqual(r["z"], [-1, 7])
            self.assertEqual(r["center"], [3, -1])
        self.assertEqual(compile_groups(steps, groups), rows)

    def test_rotated_and_translated(self):
        steps, groups = fixture()
        steps, groups = steps[:1], groups[1:]
        groups[0].update(members=[2, 3, 4], phase_deg=-18)
        for i in range(3):
            a = math.radians(-18+120*i)
            c, s = math.cos(a), math.sin(a)
            points = [[3+c*x-s*y, -1+s*x+c*y] for x, y in
                      ((15, -10), (22, -10), (22, 10), (15, 10))]
            steps.append(dict(op="section_prism", mode="subtract", vertices=points, axis="Z", lo=-2, hi=5))
        for row in compile_groups(steps, groups):
            self.assertAlmostEqual(row["point"][0], row["nominal"][0])
            self.assertAlmostEqual(row["point"][1], row["nominal"][1])
        groups[0]["members"].reverse()
        with self.assertRaisesRegex(ValueError, "step 4"):
            compile_groups(steps, groups)

    def test_strict_group(self):
        for change in (dict(estimated=True), dict(estimated=0), dict(extra=1), dict(kind="thread"),
                       dict(center=[0, False]), dict(center=[3, -1, 2]), dict(id=""),
                       dict(members=[2, 2]), dict(members=[2, 3.0]), dict(members=[0, 1]),
                       dict(members=[2]), dict(members=list(range(65))), dict(members=[True, 3]),
                       dict(diameter=0), dict(diameter=.01), dict(diameter=math.inf),
                       dict(phase_deg=False), dict(phase_deg=math.nan), dict(tolerance_mm=0),
                       dict(tolerance_mm=.251), dict(tolerance_mm=math.nan)):
            steps, groups = fixture()
            groups[0].update(change)
            with self.subTest(change=change), self.assertRaises(ValueError):
                compile_groups(steps, groups)

    def test_group_count_and_global_uniqueness(self):
        steps, groups = fixture()
        for bad in ([], groups*9, [*groups, groups[0]], [*groups, dict(groups[0], id="other")]):
            with self.assertRaises(ValueError):
                compile_groups(steps, bad)

    def test_failed_bores(self):
        for change in (dict(origin=[13.04, -.96, 7]), dict(origin=[12, -1, 7]),
                       dict(dir=[.01, 0, -1]), dict(h=False), dict(op="cone"), dict(mode="unite")):
            steps, groups = fixture()
            steps[1].update(change)
            with self.subTest(change=change), self.assertRaisesRegex(ValueError, "step 2"):
                compile_groups(steps, groups)

    def test_failed_flats(self):
        for vertices in ([[18,-11],[13,-11],[13,9],[18,9]],
                         [[18,1],[25,1],[25,9],[18,9]],
                         [[18,-11],[25,-11],[25,9],[18.02,9]],
                         [[18,-11],[25,-11],[25,9],[18,9],[18,-1]],
                         [[17,-11],[25,-11],[25,9],[17,9]],
                         [[25,-11],[25,9],[18,9],[18,-11,20,-1]]):
            steps, groups = fixture()
            steps[3]["vertices"] = vertices
            with self.subTest(vertices=vertices), self.assertRaisesRegex(ValueError, "step 4"):
                compile_groups(steps, groups)

    def test_arc_inward_extremum(self):
        steps, groups = fixture()
        steps[3]["vertices"] = [[18,-3],[25,-3],[25,8],[19,8],[19,4,17.5,6],[18,4]]
        with self.assertRaisesRegex(ValueError, "step 4: flat arc"):
            compile_groups(steps, groups)
        steps[3]["vertices"][4][2] = 20
        self.assertEqual(compile_groups(steps, groups)[2]["point"], [18, -1])
