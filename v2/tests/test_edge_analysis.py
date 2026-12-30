from copy import deepcopy
from unittest import TestCase

from p9.edge_analysis import analyze_rims
from p9.selection import select_hole_rims
from p9.topology_schema import validate_snapshot


def flange(height=10, centers=((30, 0), (-30, 0), (0, 30), (0, -30))):
    caps = [dict(id=f"f{i}", kind="plane", bounds_mm=[-40, -40, z, 40, 40, z],
                 edge_ids=[]) for i, z in enumerate((0, height), 1)]
    faces, edges = list(caps), []
    rings = [(0, 0, 40), (0, 0, 15)] + [(x, y, 4) for x, y in centers]
    for i, (x, y, radius) in enumerate(rings, 3):
        refs = []
        for cap in caps:
            z = cap["bounds_mm"][2]
            key = f"e{len(edges)+1}"
            refs.append(key)
            cap["edge_ids"].append(key)
            edges.append(dict(id=key, kind="circle",
                              bounds_mm=[x-radius, y-radius, z, x+radius, y+radius, z]))
        faces.append(dict(id=f"f{i}", kind="cylinder", axis=[0, 0, 1], internal=i != 3,
                          edge_ids=refs, radius_mm=radius,
                          bounds_mm=[x-radius, y-radius, 0, x+radius, y+radius, height]))
    return validate_snapshot(dict(schema=1, units="mm", bounds_mm=[-40, -40, 0, 40, 40, height],
                                  faces=faces, edges=edges))


class RimAnalysisTests(TestCase):
    def test_flange_both_sides(self):
        s = flange()
        original = deepcopy(s)
        for side in ("top", "bottom"):
            expected = [dict(row, wall_height_mm=10, radial_clearance_mm=6,
                             max_equal_setback_mm=3)
                        for row in select_hole_rims(s, 8, 4, side)]
            self.assertEqual(analyze_rims(s, 8, 4, side), expected)
        self.assertEqual(s, original)
        self.assertEqual(analyze_rims(s, 30, 1)[0]["radial_clearance_mm"], 11)

    def test_neighbor_limits_equal_setback(self):
        rows = analyze_rims(flange(centers=((25, 0), (25, 10))), 8, 2)
        for row in rows:
            self.assertEqual(row["radial_clearance_mm"], 2)
            self.assertEqual(row["max_equal_setback_mm"], 1)

    def test_thin_wall(self):
        for row in analyze_rims(flange(height=2), 8, 4):
            self.assertEqual(row["max_equal_setback_mm"], 2)
            self.assertEqual(row["wall_height_mm"], 2)

    def test_line_and_diagonal_lower_bound(self):
        s = flange(centers=((30, 0),))
        top = s["faces"][1]
        top["edge_ids"].append("e7")
        s["edges"].append(dict(id="e7", kind="line", bounds_mm=[35, -5, 10, 35, 5, 10]))
        self.assertEqual(analyze_rims(validate_snapshot(s), 8, 1)[0]["radial_clearance_mm"], 1)
        s["edges"][-1]["bounds_mm"][3] = 38
        self.assertEqual(analyze_rims(s, 8, 1)[0]["radial_clearance_mm"], 1)
        s["edges"][-1]["bounds_mm"][0] = 29
        with self.assertRaises(ValueError):
            analyze_rims(s, 8, 1)

    def test_unsupported_or_ambiguous(self):
        for x in (36, 37, 19, 18, 0):
            with self.subTest(x=x), self.assertRaises(ValueError):
                analyze_rims(flange(centers=((x, 0),)), 8, 1)
        s = flange()
        s["edges"][1]["kind"] = "other"
        with self.assertRaises(ValueError):
            analyze_rims(s, 8, 4)
        self.assertEqual(len(analyze_rims(s, 8, 4, "bottom")), 4)
        with self.assertRaises(ValueError):
            analyze_rims(s, 8, 3, "bottom")
