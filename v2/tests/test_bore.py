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
