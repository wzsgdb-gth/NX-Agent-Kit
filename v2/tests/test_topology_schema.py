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


class PlaneOrientationTests(unittest.TestCase):
    """Offline UF contract checks on the separate detailed survey format."""

    def sample_survey(self, normal, containment, sign=-1, uv=(10., 14., -4., 4.)):
        from types import SimpleNamespace as NS
        from p9 import topology_journal
        plane = NS(Tag=2, GetEdges=lambda: [])
        cylinder = NS(Tag=3, GetEdges=lambda: [])
        body = NS(Tag=1, GetEdges=lambda: [], GetFaces=lambda: [plane, cylinder])
        xyz = [[1,0,0],[0,1,0],[0,0,1]]
        self.probes = []

        def props(tag, params):
            self.probes.append((tag, params))
            return ([params[0], params[1], 5.], None, None, None, None, normal, None)

        m = NS(AskFaceUvMinmax=lambda tag: uv, AskFaceProps=props,
               AskFaceData=lambda tag: (22 if tag == 2 else 16, [12,0,5], [0,0,1], None, 1., 0., sign),
               AskBodyConsistency=lambda tag: (0,), AskPointContainment=containment)
        box = NS(AskBoundingBoxExact=lambda tag, csys: ([10,-4,0], xyz, [4,8,5]))
        data = topology_journal.survey(None, NS(Features=[]), NS(Modeling=m, ModlGeneral=box), body, 1.)
        self.assertNotIn("outward_normal", data["faces"][1])
        return data["faces"][0]

    def test_sign_is_not_a_substitute_for_trimmed_surface_sampling(self):
        def containment(point, tag):
            if tag == 2:
                return 2 if point[0] == 12 else 1
            return 1 if point[2] < 5 else 2
        row = self.sample_survey([0,0,1], containment)
        self.assertEqual(row["outward_normal"], [0,0,1])
        self.assertEqual(row["sign"], -1)
        self.assertEqual(self.probes[:2], [(2,[12,0]), (2,[11,0])])
        self.assertIsNone(self.sample_survey([0,0,-1], containment)["outward_normal"])

    def test_opposite_axis_requires_material_on_inward_side(self):
        row = self.sample_survey([0,0,-1], lambda p,t: 1 if t == 2 or p[2] > 5 else 2, sign=1)
        self.assertEqual(row["outward_normal"], [0,0,-1])
        self.assertEqual(row["axis"], [0,0,1])

    def test_unknown_on_invalid_or_missing_orientation_evidence(self):
        def unavailable(point, tag):
            raise RuntimeError("UF unavailable")
        for test in (unavailable, lambda p,t: 1, lambda p,t: True, lambda p,t: 3):
            self.assertIsNone(self.sample_survey([0,0,1], test)["outward_normal"])
        self.assertLessEqual(len(self.probes), 17)
        for n in (None, [1,0,0], [0,0,0], [0,0,float("nan")], [0,0,True]):
            self.assertIsNone(self.sample_survey(n, lambda p,t: 1 if t == 2 or p[2] < 5 else 2)["outward_normal"])
        self.assertIsNone(self.sample_survey([0,0,1], lambda p,t: 1, uv=(0,0,0,1))["outward_normal"])
        self.assertFalse(self.probes)


class SewnSurfaceUF:
    """Two synthetic surfaces with a common X edge and different UV frames."""
    def __init__(self, fault=None):
        self.fault = fault
        self.queries = []

    def AskFaceUvMinmax(self, tag):
        return (2., 18., 4., 7.)

    def AskFaceProps(self, tag, uv):
        import math
        x, y = (uv[0]-2., uv[1]-4.) if tag == 10 else (40.-uv[1], uv[0])
        if self.fault == "collapsed":
            x = 8.
        angle = math.radians(30. if tag == 10 else 150.-(x-9.)**2)
        normal = [0., math.sin(angle), math.cos(angle)]
        point = [x, y*normal[2], -y*normal[1]]
        if tag == 20 and x == 9.:
            if self.fault == "props":
                point[2] += .00011
            if self.fault == "zero":
                normal = [0., 0., 0.]
            if self.fault == "nan":
                normal[1] = float("nan")
        return point, None, None, None, None, normal, None

    def AskMinimumDist(self, edge, other, first, guess, second, point):
        import math
        if (edge, other, first, second) != (91, 0, 0, 1):
            raise ValueError("expected edge-to-point query")
        x, y, z = point
        dist = math.hypot(y, z)
        if self.fault == "ambiguous":
            dist = 0.
        if self.fault == "missing" or (self.fault == "edge" and x == 9.):
            dist = .00011
        return dist, [x, 0., 0.], point

    def AskPointContainment(self, point, tag):
        return 2 if tag == 20 and point[0] == 9. and self.fault == "trim" else 3

    def AskFaceParm(self, tag, point):
        x = point[0]
        self.queries.append((tag, x))
        closest = list(point)
        if tag == 20 and x == 9.:
            if self.fault == "unavailable":
                raise RuntimeError("no UV solution")
            closest[2] += .00011 if self.fault == "projection" else .00004
        return ([x+2., 4.] if tag == 10 else [0., 40.-x]), closest


class SewnNormalsTests(unittest.TestCase):
    def measure(self, model, tags=(10, 20), count=1):
        from p9.topology_journal import _sewn_normals
        return _sewn_normals(model, {91+i: i for i in range(count)}, tags,
                             [dict(edges=list(range(count))) for tag in tags],
                             [dict(ends=[[15 if model.fault=="short" else 16,0,0],[0,0,0]])]*count)

    def assert_incomplete(self, report):
        self.assertIs(report["complete"], False)
        self.assertNotIn("peak_edge", report)
        self.assertNotIn("by_edge", report)
        self.assertIsNone(report["max_angle_deg"])
        self.assertIsNone(report["max_residual_mm"])

    def test_fifteen_interior_samples_on_both_surfaces(self):
        model = SewnSurfaceUF()
        result = self.measure(model)
        self.assertTrue(result["complete"])
        self.assertEqual(result["scope"], "sampled_edge_normals")
        self.assertEqual((result["edges"], result["samples"]), (1, 15))
        self.assertEqual(model.queries, [(tag, x) for x in range(1, 16) for tag in (10, 20)])
        # 30 vs 150 degrees. Taking abs(dot) would incorrectly report 60.
        self.assertAlmostEqual(result["max_angle_deg"], 120.)
        self.assertEqual(max(result["by_edge"][0]["angles_deg"]), result["max_angle_deg"])
        self.assertEqual(result["peak_edge"], 0)
        self.assertEqual(result["peak_face_fraction"], 9/16)
        self.assertAlmostEqual(result["max_residual_mm"], .00004)

    def test_unavailable_or_invalid_late_sample_discards_partial_maximum(self):
        for fault in ("edge", "projection", "props", "unavailable", "zero", "nan", "trim"):
            with self.subTest(fault=fault):
                report = self.measure(SewnSurfaceUF(fault))
                self.assert_incomplete(report)
                self.assertEqual(report["samples"], 8)

    def test_requires_distinct_points_on_one_identified_side(self):
        for fault in ("missing", "ambiguous", "collapsed", "short"):
            with self.subTest(fault=fault):
                self.assert_incomplete(self.measure(SewnSurfaceUF(fault)))

    def test_only_manifold_edges_with_two_distinct_owners(self):
        for tags in ((), (10,), (10, 10), (10, 20, 30)):
            with self.subTest(tags=tags):
                model = SewnSurfaceUF()
                self.assert_incomplete(self.measure(model, tags))
                self.assertFalse(model.queries)

    def test_no_edges_and_oversized_sets_do_not_sample(self):
        for count in (0, 65):
            with self.subTest(count=count):
                model = SewnSurfaceUF()
                result = self.measure(model, count=count)
                self.assert_incomplete(result)
                self.assertEqual(result["edges"], count)
                self.assertFalse(model.queries)

    def test_trimmed_owner_can_be_first_or_second(self):
        class Trimmed(SewnSurfaceUF):
            def AskFaceUvMinmax(self, tag):
                if tag == 10:
                    # A partial side crosses the midpoint but misses the ends.
                    return (1., 19., 4., 7.)
                return (0., 3., 24., 40.)

        forward = self.measure(Trimmed())
        reverse = self.measure(Trimmed(), (20, 10))
        self.assertEqual(forward, reverse)
        self.assertTrue(forward["complete"])
        self.assertEqual(forward["samples"], 15)
        self.assertEqual(forward["peak_face_fraction"], 7/16)
        self.assertAlmostEqual(forward["max_angle_deg"], 120.)

    def test_two_full_sides_choose_the_same_positions_in_either_order(self):
        class Both(SewnSurfaceUF):
            def AskFaceUvMinmax(self, tag):
                return (0., 3., 24., 40.) if tag == 20 else super().AskFaceUvMinmax(tag)
        forward = self.measure(Both())
        self.assertTrue(forward["complete"])
        self.assertEqual(forward, self.measure(Both(), (20, 10)))

    def test_other_valid_owner_does_not_mask_ambiguous_or_inconsistent_side(self):
        class Conflict(SewnSurfaceUF):
            def AskFaceUvMinmax(self, tag):
                if tag == 20:
                    # Both U limits can lie within the seam threshold.
                    return (0., .00005 if self.fault == "narrow" else 3., 24., 40.)
                return super().AskFaceUvMinmax(tag)

            def AskFaceProps(self, tag, uv):
                props = super().AskFaceProps(tag, uv)
                if tag == 20 and uv == [0., 26.] and self.fault == "off_edge":
                    props[0][1] = .001
                return props

        for tags in ((10, 20), (20, 10)):
            for fault in ("narrow", "off_edge", "trim", "zero"):
                with self.subTest(tags=tags, fault=fault):
                    report = self.measure(Conflict(fault), tags)
                    self.assert_incomplete(report)
                    if fault == "off_edge":
                        # Candidate 2 reaches X=14 on its second sample. A
                        # projection-only check from candidate 1 would fail late.
                        self.assertEqual(report["samples"], 1)
