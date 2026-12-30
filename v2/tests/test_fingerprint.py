from copy import deepcopy
from unittest import TestCase

from p9.fingerprint import geometry_fingerprint


def plate():
    """Synthetic partial topology of a plate with two through holes."""
    faces, edges = [], []
    for i, x in enumerate((-12, 12)):
        refs = []
        for z in (0, 10):
            key = f"rim-{i}-{z}"
            refs.append(key)
            edges.append(dict(id=key, kind="circle", bounds_mm=[x-4, -4, z, x+4, 4, z]))
        faces.append(dict(id=f"hole-{i}", kind="cylinder", axis=[0, 0, 1],
                          radius_mm=4, internal=True, edge_ids=refs,
                          bounds_mm=[x-4, -4, 0, x+4, 4, 10]))
    for z in (0, 10):
        faces.append(dict(id=f"cap-{z}", kind="plane", bounds_mm=[-40, -20, z, 40, 20, z],
                          edge_ids=[f"rim-{i}-{z}" for i in range(2)]))
    return dict(schema=1, units="mm", bounds_mm=[-40, -20, 0, 40, 20, 10],
                faces=faces, edges=edges)


class FingerprintTests(TestCase):
    def test_cone_is_distinct_from_plane_and_other(self):
        data = plate()
        labels = set()
        for kind in ("cone", "other", "plane"):
            data["faces"][2]["kind"] = kind
            labels.add(geometry_fingerprint(data))
        self.assertEqual(len(labels), 3)

    def test_axis_length_with_extreme_scales(self):
        data = plate()
        axis = data["faces"][0]
        axis["axis"] = [1, -2, 3]
        expected = geometry_fingerprint(data)
        for scale in (1e-200, 1e200):
            axis["axis"] = [scale, -2*scale, 3*scale]
            self.assertEqual(geometry_fingerprint(data), expected)

    def test_reopened_and_reordered(self):
        data = plate()
        before = deepcopy(data)
        expected = geometry_fingerprint(data)
        self.assertEqual(data, before)
        self.assertRegex(expected, r"^[0-9a-f]{64}$")
        data["faces"].reverse()
        data["edges"].reverse()
        for edge in data["edges"]:
            edge["id"] = "new-" + edge["id"]
        for face in data["faces"]:
            face["id"] = "new-" + face["id"]
            face["edge_ids"] = ["new-" + k for k in reversed(face["edge_ids"])]
        self.assertEqual(geometry_fingerprint(data), expected)

    def test_precision_and_axis_sign(self):
        data = plate()
        expected = geometry_fingerprint(data)
        data["faces"][0]["axis"] = [-1e-12, 0, -1]
        data["faces"][0]["radius_mm"] += 1e-11
        data["edges"][0]["bounds_mm"][2] = -1e-12
        data["bounds_mm"][0] = -40.0000000001
        self.assertEqual(geometry_fingerprint(data), expected)

    def test_move_one_hole_without_resizing(self):
        data = plate()
        expected = geometry_fingerprint(data)
        for obj in [data["faces"][0], *data["edges"][:2]]:
            for i in (0, 3):
                obj["bounds_mm"][i] += 0.01
        self.assertNotEqual(geometry_fingerprint(data), expected)

    def test_type_axis_size_and_sense(self):
        expected = geometry_fingerprint(plate())
        for field, value in (("kind", "other"), ("axis", [1, 0, 0]),
                             ("radius_mm", 4.01), ("internal", False)):
            with self.subTest(field=field):
                data = plate()
                data["faces"][0][field] = value
                self.assertNotEqual(geometry_fingerprint(data), expected)
        data = plate()
        data["edges"][0]["kind"] = "line"
        self.assertNotEqual(geometry_fingerprint(data), expected)

    def test_adjacency_with_equal_edge_bounds(self):
        data = plate()
        for edge in data["edges"]:
            edge["bounds_mm"] = [-1, -1, 0, 1, 1, 0]
        expected = geometry_fingerprint(data)
        # Same label counts and degrees, but two edges now connect the first
        # cylinder to the same cap instead of one edge per cap.
        top, bottom = data["faces"][2:]
        top["edge_ids"][1], bottom["edge_ids"][0] = bottom["edge_ids"][0], top["edge_ids"][1]
        self.assertNotEqual(geometry_fingerprint(data), expected)

    def test_unsupported_input(self):
        for field, value in (("schema", 2), ("units", "in")):
            with self.assertRaises(ValueError):
                geometry_fingerprint(dict(plate(), **{field: value}))
        data = plate()
        data["faces"][0]["axis"] = [0, 0, 0]
        with self.assertRaises(ValueError):
            geometry_fingerprint(data)
