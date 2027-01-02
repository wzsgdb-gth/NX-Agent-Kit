# SPDX-License-Identifier: LicenseRef-NXAK-Personal-1.1
"""Synthetic UF ray fixtures. These tests do not use a recipe or start NX."""
from copy import deepcopy
from types import SimpleNamespace as NS
from unittest import TestCase

import section_probe776 as probe


def spec(**changes):
    return dict(dict(origin=[5, 0, 0], axis=[2, 0, 0], up=[0, 1, 0], offsets=[2, 3, 9]), **changes)


class Model:
    def TraceARay(self, n, tags, pt, axis, transform, limit):
        points = {2: [0, 4, 6, 10], 3: [0, 5, 10], 9: []}[pt[1]]
        return len(points), [NS(HitBody=7, HitPoint=[x, pt[1], 0.],
                                HitNormal=[0, 1, 0] if x == 5 else
                                [-1 if x in (0, 6) else 1, 0, 0])
                             for x in (points if axis[0] > 0 else reversed(points))]

    def AskPointContainment(self, pt, tag):
        x = pt[0]
        if pt[1] == 9:
            return 2
        if x in (0, 4, 6, 10):
            return 3
        return 1 if 0 < x < 4 or 6 < x < 10 else 2


def extract(model):
    uf = NS(Modeling=model, ModlGeneral=NS(AskBoundingBox=lambda _: [0, 0, -1, 10, 6, 1]))
    nx = NS(BasePart=NS(Units=NS(Millimeters=1)), UF=NS(UFSession=NS(GetUFSession=lambda: uf)))
    part = NS(Tag=1, ComponentAssembly=NS(RootComponent=None), PartUnits=1,
              Bodies=[NS(Tag=7, IsSolidBody=True)])
    return probe.extract(nx, NS(Parts=NS(Work=part, Display=part)), spec())


class SectionRows(TestCase):
    def test_bounded_frame(self):
        for change in [dict(axis=[0, 0, 0]), dict(up=[1, 0, 0]), dict(offsets=[]),
                       dict(offsets=[0, 0]), dict(offsets=list(range(65))), dict(offsets=[True]),
                       dict(origin=[0, 0, float("inf")]), dict(recipe={})]:
            with self.subTest(change=change), self.assertRaises(ValueError):
                probe.validate(spec(**change))

    def test_signed_spans_empty_and_tangent(self):
        result = extract(Model())
        self.assertTrue(probe.verify_report(spec(), result))
        a, tangent, empty = result["rows"]
        self.assertEqual(a["intervals"], [[-5, -1], [1, 5]])
        self.assertEqual(tangent["reason"], "tangent_or_boundary")
        self.assertTrue(tangent["uncertain"])
        self.assertIsNone(tangent["error_mm"])
        self.assertEqual(empty["intervals"], [])
        self.assertFalse(empty["uncertain"])
        self.assertTrue(result["uncertain"])

    def test_ray_mismatch_and_overflow(self):
        class Shift(Model):
            def TraceARay(self, n, tags, pt, axis, transform, limit):
                count, hits = super().TraceARay(n, tags, pt, axis, transform, limit)
                if hits and axis[0] < 0:
                    hits[0].HitPoint[0] += .05
                return count, hits

        self.assertEqual(extract(Shift())["rows"][0]["reason"], "ray_disagreement")
        model = Model()
        model.TraceARay = lambda *args: (65, [])
        result = extract(model)
        self.assertIsNone(result["max_error_mm"])
        self.assertTrue(all(row["reason"] == "hit_limit" for row in result["rows"]))

    def test_containment_is_independent(self):
        model = Model()
        model.AskPointContainment = lambda *args: 2
        self.assertEqual(extract(model)["rows"][0]["reason"], "containment_mismatch")

    def test_rejects_malformed_evidence(self):
        report = extract(Model())
        for path, field, value in [
            ([], "uncertain", False), ([], "max_error_mm", True), ([], "method", "estimated"),
            (["spec"], "axis", [0, 0, 1]), (["rows", 0], "offset", 3),
            (["rows", 0], "intervals", [[0, 3], [1, 5]]), (["rows", 0], "intervals", [[1, 2]]*33),
            (["rows", 1], "intervals", [[1, 2]]), (["rows", 1], "uncertain", False),
            (["rows", 0], "error_mm", float("nan")), (["rows", 1], "reason", "made up"),
        ]:
            modified = deepcopy(report)
            target = modified
            for node in path:
                target = target[node]
            target[field] = value
            with self.subTest(field=field, value=value), self.assertRaises(ValueError):
                probe.verify_report(spec(), modified)


class SeamModel:
    """Material from X=0 to X=width. Two sloping faces meet at each end."""
    def __init__(self, width=10.):
        self.width = width
        self.edges = {11: [101], 12: [101], 21: [201], 22: [201]}
        self.distances = {101: 0., 201: width}
        self.forward = [self.hit(11, 0., [-.8, .6, 0.]), self.hit(12, 0., [-.8, -.6, 0.]),
                        self.hit(21, width, [.6, .8, 0.]), self.hit(22, width, [.6, -.8, 0.])]
        self.reverse = deepcopy(self.forward[::-1])
        self.samples = []
        self.override = {}

    @staticmethod
    def hit(face, x, normal):
        return NS(HitPoint=[x, 0., 0.], HitNormal=normal, HitBody=7, HitFace=face)

    def GetFaces(self):
        return [NS(Tag=f, GetEdges=lambda f=f: [NS(Tag=e) for e in self.edges[f]])
                for f in self.edges]

    def AskMinimumDist(self, edge, other, first, guess, second, point):
        if (other, first, second) != (0, 0, 1):
            raise ValueError("expected edge-to-point query")
        x = self.distances[edge]
        return abs(x-point[0]), [x, 0., 0.], list(point)

    def TraceARay(self, n, tags, pt, axis, transform, limit):
        hits = self.forward if axis[0] > 0 else self.reverse
        return len(hits), hits

    def AskPointContainment(self, pt, tag):
        x = round(pt[0], 9)
        self.samples.append(x)
        if x in self.override:
            return self.override[x]
        if x in (0., self.width):
            return 3
        return 1 if 0. < x < self.width else 2

    def row(self, sign=1):
        return probe._row(self, 7, [0., 0., 0.], [sign, 0., 0.],
                          [0., -1., -1., self.width, 1., 1.], 8, self, {})

    def seam(self, count=2):
        return probe._seam(self, [(0., h) for h in self.forward[:count]], self, [1., 0., 0.], {})


class SeamTests(TestCase):
    def test_shared_edges_both_directions(self):
        for sign, expected in [(1, [[0., 10.]]), (-1, [[-10., 0.]])]:
            m = SeamModel()
            self.assertTrue(m.seam())
            self.assertEqual(m.row(sign), (expected, 0.))
            self.assertTrue({-.005, .005, 9.995, 10.005}.issubset(m.samples))

    def test_same_face_and_opposing_crossings(self):
        m = SeamModel()
        m.forward[1].HitFace = 11
        self.assertFalse(m.seam())
        with self.assertRaisesRegex(probe._Ambiguous, "unresolved_gap"):
            m.row()
        m = SeamModel()
        m.forward[1].HitNormal = [.6, -.8, 0.]
        self.assertFalse(m.seam())
        with self.assertRaisesRegex(probe._Ambiguous, "unresolved_gap"):
            m.row()

    def test_distinct_edges_off_hit_missing_evidence_or_two_common_edges(self):
        for edges, distances in [({12: [102]}, {101: 0., 102: 0.}),
                                 ({}, {101: .001}), ({}, {}), ({}, {101: float("nan")}),
                                 ({11: [101, 102], 12: [101, 102]}, {101: 0., 102: 0.})]:
            with self.subTest(edges=edges, distances=distances):
                m = SeamModel()
                m.edges.update(edges)
                m.distances = distances
                self.assertFalse(m.seam())
                with self.assertRaisesRegex(probe._Ambiguous, "unresolved_gap"):
                    m.row()

    def test_closed_vertex_ring_only(self):
        m = SeamModel()
        m.edges.update({11: [101, 103], 12: [101, 102], 13: [102, 103]})
        m.distances.update({102: 0., 103: 0.})
        m.forward[0].HitNormal = [-.8, .36, .48]
        m.forward.insert(2, m.hit(13, 0., [-.8, .36, -.48]))
        m.reverse = deepcopy(m.forward[::-1])
        self.assertTrue(m.seam(3))
        self.assertEqual(m.row(), ([[0., 10.]], 0.))
        # A connected chain is insufficient even though all three faces remain reachable.
        m.distances[103] = .1
        self.assertFalse(m.seam(3))
        with self.assertRaisesRegex(probe._Ambiguous, "unresolved_gap"):
            m.row()

    def test_unreported_neighbor_at_vertex_is_not_an_edge_pair(self):
        m = SeamModel()
        m.edges.update({11:[101,103], 12:[101,102], 13:[102,103]})
        m.distances.update({102:0., 103:0.})
        self.assertFalse(m.seam())

    def test_forward_reverse_seam_identity(self):
        m = SeamModel()
        m.reverse.pop()
        with self.assertRaisesRegex(probe._Ambiguous, "ray_disagreement"):
            m.row()
        m = SeamModel()
        m.edges.update({31: [301], 32: [301]})
        m.distances[301] = 0.
        m.reverse[-1].HitFace, m.reverse[-2].HitFace = 31, 32
        with self.assertRaisesRegex(probe._Ambiguous, "ray_disagreement"):
            m.row()

    def test_thin_wall_not_merged(self):
        with self.assertRaisesRegex(probe._Ambiguous, "unresolved_gap"):
            SeamModel(.00015).row()

    def test_midpoints_alone_do_not_prove_material_near_seam(self):
        for location, wrong in [(-.005, 1), (.005, 2), (9.995, 2), (10.005, 1), (.005, 3)]:
            with self.subTest(location=location, state=wrong):
                m = SeamModel()
                m.override[location] = wrong
                with self.assertRaisesRegex(probe._Ambiguous, "containment_mismatch"):
                    m.row()
