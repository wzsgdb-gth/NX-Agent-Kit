import copy
import unittest

from p9.topology_schema import validate_snapshot


BOX = [-5, -5, 0, 5, 5, 10]
RIM = [-5, -5, 10, 5, 5, 10]


def sample():
    return {
        "schema": 1, "units": "mm", "bounds_mm": BOX.copy(),
        "faces": [
            dict(id="f8", kind="cylinder", bounds_mm=BOX.copy(), edge_ids=["e2"],
                 axis=[0, 0, 1], radius_mm=5.0, internal=False),
            dict(id="f2", kind="plane", bounds_mm=RIM.copy(), edge_ids=["e2"]),
        ],
        "edges": [dict(id="e2", kind="circle", bounds_mm=RIM.copy())],
    }


class TopologySchemaTests(unittest.TestCase):
    def test_sparse_ids_shared_edge_and_no_mutation(self):
        data = sample()
        data["faces"][0]["bounds_mm"][0] -= .0001
        before = copy.deepcopy(data)
        self.assertIs(validate_snapshot(data), data)
        self.assertEqual(data, before)

    def test_cone_has_only_common_face_fields(self):
        data = sample()
        data["faces"][1]["kind"] = "cone"
        self.assertIs(validate_snapshot(data), data)
        data["faces"][1]["axis"] = [0, 0, 1]
        with self.assertRaises(ValueError):
            validate_snapshot(data)

    def test_edgeless_face(self):
        data = sample()
        data["faces"] = [dict(id="f1", kind="other", bounds_mm=BOX, edge_ids=[])]
        data["edges"] = []
        self.assertIs(validate_snapshot(data), data)

    def test_root_and_records(self):
        for bad in (None, [], {}, dict(sample(), extra=1), dict(sample(), schema=True),
                    dict(sample(), schema=1.0), dict(sample(), units="inch"),
                    dict(sample(), faces=[]), dict(sample(), edges={}),
                    dict(sample(), faces=[None]), dict(sample(), edges=[[]])):
            with self.assertRaises(ValueError):
                validate_snapshot(bad)
        for section, key, value in (
            ("faces", "id", "f0"), ("faces", "id", "e1"), ("edges", "id", "e01"),
            ("faces", "id", []), ("faces", "kind", "line"), ("edges", "kind", {}),
            ("edges", "extra", 1), ("faces", "edge_ids", "e2"),
            ("faces", "edge_ids", [[]]), ("faces", "edge_ids", ["e2", "e2"]),
            ("faces", "edge_ids", ["e9"]), ("faces", "axis", [0, 0, 0]),
            ("faces", "axis", [0, 1]), ("faces", "axis", [0, 0, float("nan")]),
            ("faces", "radius_mm", -5), ("faces", "radius_mm", True),
            ("faces", "internal", 0),
        ):
            data = sample()
            data[section][0][key] = value
            with self.subTest(field=key, value=value), self.assertRaises(ValueError):
                validate_snapshot(data)

    def test_bounds(self):
        for bad in (None, [0]*5, [0]*6, [0, 3, 0, 1, 2, 3]):
            with self.assertRaises(ValueError):
                validate_snapshot(dict(sample(), bounds_mm=bad))
        for bad in (True, None, "1", float("nan"), float("inf"), 10**1000):
            data = sample()
            data["edges"][0]["bounds_mm"][4] = bad
            with self.assertRaises(ValueError):
                validate_snapshot(data)

    def test_duplicates_and_orphans(self):
        for section in ("faces", "edges"):
            data = sample()
            data[section].append(data[section][0])
            with self.assertRaises(ValueError):
                validate_snapshot(data)
        data = sample()
        data["edges"].append(dict(data["edges"][0], id="e4"))
        with self.assertRaises(ValueError):
            validate_snapshot(data)

    def test_limits(self):
        data = sample()
        data["edges"] = [dict(data["edges"][0], id=f"e{i+1}") for i in range(6000)]
        data["faces"] = [dict(data["faces"][1], id=f"f{i+1}", edge_ids=[]) for i in range(2000)]
        for i in range(4):
            data["faces"][i]["edge_ids"] = [e["id"] for e in data["edges"]]
        self.assertIs(validate_snapshot(data), data)
        for section, item in (("faces", dict(data["faces"][-1], id="f2001")),
                              ("edges", dict(data["edges"][0], id="e6001"))):
            with self.assertRaisesRegex(ValueError, "count"):
                validate_snapshot(dict(data, **{section: data[section] + [item]}))
        data["faces"][-1]["edge_ids"] = ["e1"]
        with self.assertRaisesRegex(ValueError, "reference limit"):
            validate_snapshot(data)
