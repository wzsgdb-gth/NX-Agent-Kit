from unittest import TestCase

from p9.bore import classify_bores
from p9.topology_schema import validate_snapshot


def plate():
    faces = []
    edges = []

    def plane(bounds):
        faces.append(dict(id=f"f{len(faces)+1}", kind="plane", bounds_mm=bounds, edge_ids=[]))
        return faces[-1]

    def bore(x, r, low, high):
        z, Z = low["bounds_mm"][2], high["bounds_mm"][2]
        ids = []
        for cap, h in [(low, z), (high, Z)]:
            key = f"e{len(edges)+1}"
            ids.append(key)
            cap["edge_ids"].append(key)
            edges.append(dict(id=key, kind="circle", bounds_mm=[x-r, 30-r, h, x+r, 30+r, h]))
        faces.append(dict(id=f"f{len(faces)+1}", kind="cylinder", radius_mm=r, internal=True,
                          axis=[0, 0, -1], edge_ids=ids, bounds_mm=[x-r, 30-r, z, x+r, 30+r, Z]))

    bottom = plane([0, 0, 0, 100, 60, 0])
    top = plane([0, 0, 20, 100, 60, 20])
    floor = plane([16, 26, 8, 24, 34, 8])
    shoulder = plane([43, 23, 14, 57, 37, 14])
    bore(20, 4, floor, top)
    bore(50, 4, bottom, shoulder)
    bore(50, 7, shoulder, top)
    bore(80, 4, bottom, top)
    return dict(schema=1, units="mm", bounds_mm=[0, 0, 0, 100, 60, 20], faces=faces, edges=edges)


class BoreTests(TestCase):
    def test_three_holes(self):
        s = plate()
        s["faces"].reverse()
        self.assertEqual(classify_bores(validate_snapshot(s)), [
            dict(kind="blind", face_ids=["f5"]),
            dict(kind="counterbore", face_ids=["f7", "f6"]),
            dict(kind="through", face_ids=["f8"])
        ])

    def test_external_and_chamfer(self):
        s = plate()
        s["faces"][-1]["internal"] = False
        s["faces"][3]["kind"] = "other"
        rows = classify_bores(validate_snapshot(s))
        self.assertEqual([row["kind"] for row in rows], ["blind", "unsupported", "unsupported"])

    def test_ambiguous_never_through(self):
        for case in ("split", "arc", "open", "tilted", "rim"):
            s = plate()
            wall = s["faces"][-1]
            if case == "split":
                wall["edge_ids"].append("e9")
                s["edges"].append(dict(s["edges"][-1], id="e9"))
            elif case == "arc":
                s["edges"][-1]["kind"] = "other"
            elif case == "open":
                s["faces"][1]["edge_ids"].remove("e8")
            elif case == "tilted":
                wall["axis"] = [1, 0, 1]
            else:
                s["edges"][-1]["bounds_mm"][5] -= 1
                s["edges"][-1]["bounds_mm"][2] -= 1
            with self.subTest(case=case):
                self.assertEqual(classify_bores(validate_snapshot(s))[-1]["kind"], "unsupported")

    def test_eccentric_step_and_nonflat_floor(self):
        s = plate()
        s["faces"][2]["kind"] = "other"
        for row in [s["faces"][5], *s["edges"][2:4]]:
            row["bounds_mm"][0] += 1
            row["bounds_mm"][3] += 1
        rows = classify_bores(validate_snapshot(s))
        self.assertEqual([r["kind"] for r in rows], ["unsupported"]*3 + ["through"])


def flared_plate(top=True, depth=3, radius=7):
    s = plate()
    side = int(top)
    wall = s["faces"][-1]
    cap = s["faces"][side]
    end = 20 if top else 0
    throat = end-depth if top else end+depth
    wall["bounds_mm"][2+3*side] = throat
    inner = s["edges"][-2+side]
    inner["bounds_mm"][2] = inner["bounds_mm"][5] = throat
    cap["edge_ids"].remove(inner["id"])
    cap["edge_ids"].append("e9")
    outer = [80-radius, 30-radius, end, 80+radius, 30+radius, end]
    s["edges"].append(dict(id="e9", kind="circle", bounds_mm=outer))
    bounds = outer.copy()
    bounds[2], bounds[5] = sorted([end, throat])
    s["faces"].append(dict(id="f9", kind="cone", edge_ids=["e9", inner["id"]],
                           bounds_mm=bounds))
    return s


class ConicalEntryTests(TestCase):
    def test_geometry_without_design_intent(self):
        for top in (True, False):
            s = flared_plate(top)
            s["faces"].reverse()
            row = classify_bores(validate_snapshot(s))[-1]
            self.assertEqual(row, dict(kind="conical_entry", face_ids=["f8", "f9"],
                                       entry_side="top" if top else "bottom",
                                       mouth_diameter_mm=14, diameter_mm=8,
                                       depth_mm=3, included_angle_deg=90))
        row = classify_bores(validate_snapshot(flared_plate(depth=6)))[-1]
        self.assertAlmostEqual(row["included_angle_deg"], 53.130102354)

    def test_invalid_profile(self):
        for case in ("inward", "shallow", "split", "tilted", "arc", "offset", "gap",
                     "missing_plane", "nonmanifold", "old_schema", "opposite_cone"):
            s = flared_plate()
            cone = s["faces"][-1]
            mouth = s["edges"][-1]
            if case == "inward":
                s = flared_plate(radius=3)
            elif case == "shallow":
                s = flared_plate(depth=0.001)
            elif case == "split":
                s["edges"].append(dict(mouth, id="e10"))
                cone["edge_ids"].append("e10")
            elif case == "tilted":
                s["faces"][-2]["axis"] = [0, 1, 1]
            elif case == "arc":
                mouth["kind"] = "other"
            elif case == "offset":
                for row in (mouth, cone):
                    row["bounds_mm"][0] += 0.1
                    row["bounds_mm"][3] += 0.1
            elif case == "gap":
                cone["bounds_mm"][2] += 1
            elif case == "missing_plane":
                s["faces"][1]["edge_ids"].remove("e9")
            elif case == "nonmanifold":
                s["faces"][0]["edge_ids"].append("e8")
            elif case == "old_schema":
                cone["kind"] = "other"
            elif case == "opposite_cone":
                s["faces"][0]["kind"] = "cone"
            with self.subTest(case=case):
                self.assertEqual(classify_bores(validate_snapshot(s))[-1]["kind"], "unsupported")
