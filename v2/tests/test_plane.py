from copy import deepcopy
from unittest import TestCase

from p9.plane import select_end_plane
from p9.topology_schema import validate_snapshot


def stepped_flange():
    # Three horizontal levels. The upper boss has a smaller radius than
    # the body. The lower face bounds both a center bore and the outer rim.
    faces, edges = [], []
    for name, z, outer, inner in [("f1", 3, 40, 10), ("f2", 8, 40, 20), ("f3", 11, 20, 10)]:
        refs = []
        for radius in (inner, outer):
            key = "e" + str(len(edges)+1)
            refs.append(key)
            edges.append(dict(id=key, kind="circle",
                              bounds_mm=[-radius, -radius, z, radius, radius, z]))
        faces.append(dict(id=name, kind="plane", edge_ids=refs,
                          bounds_mm=[-outer, -outer, z, outer, outer, z]))
    for i, (a, b, r) in enumerate([(0, 4, 10), (1, 3, 40), (2, 5, 20)], 4):
        lo, hi = edges[a]["bounds_mm"][2], edges[b]["bounds_mm"][2]
        faces.append(dict(id=f"f{i}", kind="cylinder", edge_ids=[edges[a]["id"], edges[b]["id"]],
                          bounds_mm=[-r, -r, lo, r, r, hi], axis=[0, 0, 1],
                          radius_mm=r, internal=r == 10))
    return validate_snapshot(dict(schema=1, units="mm", bounds_mm=[-40, -40, 3, 40, 40, 11],
                                  faces=faces, edges=edges))


class EndPlaneTests(TestCase):
    def test_stepped_flange(self):
        s = stepped_flange()
        original = deepcopy(s)
        top = select_end_plane(s)
        self.assertEqual(top, dict(face_id="f3", edge_ids=["e5", "e6"], z_mm=11, side="top"))
        self.assertEqual(select_end_plane(s, "bottom"),
                         dict(face_id="f1", edge_ids=["e1", "e2"], z_mm=3, side="bottom"))
        top["edge_ids"].clear()
        self.assertEqual(s, original)
        s["faces"].reverse()
        self.assertEqual(select_end_plane(s)["face_id"], "f3")

    def test_ambiguous_split_or_disconnected_caps(self):
        for gap in (0, 3):
            s = stepped_flange()
            s["faces"][2]["bounds_mm"][3] = -gap
            s["faces"].append(dict(id="f7", kind="plane", edge_ids=["e6"],
                                   bounds_mm=[gap, -20, 11, 20, 20, 11]))
            with self.assertRaisesRegex(ValueError, "found 2"):
                select_end_plane(validate_snapshot(s))

    def test_no_fallback_or_guess(self):
        for kind in ("sloped", "no_cap", "no_edges", "narrow", "thin", "off_plane", "missing_rim"):
            s = stepped_flange()
            cap = s["faces"][2]
            if kind == "sloped":
                cap["bounds_mm"][2] -= 0.0003
            elif kind == "no_cap":
                cap["kind"] = "other"
            elif kind == "no_edges":
                cap["edge_ids"].clear()
            elif kind == "narrow":
                cap["bounds_mm"][3] = -20
            elif kind == "thin":
                s["bounds_mm"][5] = 3.0001
            elif kind == "off_plane":
                s["edges"][4]["bounds_mm"][2] = 10
            else:
                cap["edge_ids"].pop()
            with self.subTest(kind=kind), self.assertRaises(ValueError):
                select_end_plane(validate_snapshot(s))

    def test_invalid_side(self):
        for side in (None, "", "upper", False, []):
            with self.assertRaises(ValueError):
                select_end_plane(stepped_flange(), side)
