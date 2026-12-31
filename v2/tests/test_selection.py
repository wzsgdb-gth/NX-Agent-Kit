from copy import deepcopy
from unittest import TestCase

from p9.selection import select_hole_rims
from p9.topology_schema import validate_snapshot


def flange():
    top = dict(id="f1", kind="plane", bounds_mm=[-40, -40, 15, 40, 40, 15], edge_ids=[])
    bottom = dict(id="f2", kind="plane", bounds_mm=[-40, -40, 5, 40, 40, 5], edge_ids=[])
    faces, edges = [top, bottom], []
    for label, x, y, r in [
        ("outer", 0, 0, 40), ("east", 30, 0, 4), ("center", 0, 0, 15),
        ("north", 0, 30, 4), ("west", -30, 0, 4), ("south", 0, -30, 4)
    ]:
        ring_ids = []
        for cap in (bottom, top):
            z = cap["bounds_mm"][2]
            key = f"e{len(edges)+1}"
            cap["edge_ids"].append(key)
            ring_ids.append(key)
            edges.append(dict(id=key, kind="circle",
                              bounds_mm=[x-r, y-r, z, x+r, y+r, z]))
        faces.append(dict(id=f"f{len(faces)+1}", kind="cylinder", internal=label != "outer",
                          axis=[0, 0, -2 if label == "east" else 1],
                          radius_mm=r, bounds_mm=[x-r, y-r, 5, x+r, y+r, 15],
                          edge_ids=ring_ids))
    return validate_snapshot(dict(schema=1, units="mm", bounds_mm=[-40, -40, 5, 40, 40, 15],
                                  faces=faces, edges=edges))


class HoleSelection(TestCase):
    def test_flange_top_and_bottom(self):
        s = flange()
        initial = deepcopy(s)
        for side, z in (("top", 15), ("bottom", 5)):
            expected = [
                dict(face_id=face, edge_id="e"+str(edge + (side == "top")),
                     center_mm=[x, y, z], diameter_mm=8)
                for face, edge, x, y in [
                    ("f7", 9, -30, 0), ("f8", 11, 0, -30),
                    ("f6", 7, 0, 30), ("f4", 3, 30, 0)]
            ]
            self.assertEqual(select_hole_rims(s, 8, 4, side), expected)
        self.assertEqual(s, initial)
        s["faces"].reverse()
        self.assertEqual(select_hole_rims(s, 8, 4, "bottom"), expected)

    def test_wrong_count_outer_or_invalid_input(self):
        s = flange()
        for args in [(8, 1), (8, 5), (80, 1), (8, True), (8, 0), (8, 4, "up"),
                     (8, 4.0), (True, 1), (float("nan"), 1), (float("inf"), 1),
                     (-8, 4), (8.002, 4), (10**400, 1)]:
            with self.subTest(args=args), self.assertRaises(ValueError):
                select_hole_rims(s, *args)
        self.assertEqual(len(select_hole_rims(s, 8.0005, 4)), 4)
        s["units"] = "in"
        with self.assertRaises(ValueError):
            select_hole_rims(s, 8, 4)

    def test_unsupported_or_ambiguous_geometry(self):
        for change in ("tilted", "blind", "arc", "line", "split", "extra_neighbor",
                       "missing_cap", "sloped_cap", "wrong_diameter", "double_top"):
            s = flange()
            top, bottom, _, east = s["faces"][:4]
            low, high = s["edges"][2:4]
            if change == "tilted":
                east["axis"] = [1, 0, 0]
            elif change == "blind":
                east["bounds_mm"][2] = 7
            elif change == "arc":
                low["bounds_mm"][3] -= 1
            elif change == "line":
                high["kind"] = "line"
            elif change == "split":
                east["edge_ids"].append("e13")
                s["edges"].append(dict(high, id="e13"))
            elif change == "extra_neighbor":
                bottom["edge_ids"].append(high["id"])
            elif change == "missing_cap":
                bottom["edge_ids"].remove(low["id"])
            elif change == "sloped_cap":
                top["bounds_mm"][2] = 14
            elif change == "wrong_diameter":
                east["bounds_mm"][3] -= 1
            elif change == "double_top":
                low["bounds_mm"] = high["bounds_mm"]
                bottom["edge_ids"].remove(low["id"])
                top["edge_ids"].append(low["id"])
            with self.subTest(change=change), self.assertRaises(ValueError):
                select_hole_rims(s, 8, 4)
