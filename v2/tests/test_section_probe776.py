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


class RefinementTests(TestCase):
    def setUp(self):
        self.frames = [spec(origin=[0, 0, z], offsets=[-2, 0, 1, 3, 4, 5]) for z in (0, 1)]
        self.unknown = set()
        self.calls = []

    def measure(self, frame):
        p = probe.validate(frame)
        z = p["origin"][2]
        self.calls.append((z, p["offsets"]))
        rows = []
        for x in p["offsets"]:
            unknown = (z, x) in self.unknown
            material = -.7 < x < 2.1
            rows.append(dict(offset=x, intervals=[[0, 2]] if material and not unknown else [],
                             uncertain=unknown, reason="unresolved_gap" if unknown else "",
                             error_mm=None if unknown else 0.))
        return dict(method="uf_trace_bidirectional", units="mm", spec=p, rows=rows,
                    tolerance_mm=.0001, uncertain=any(r["uncertain"] for r in rows),
                    max_error_mm=None if all(r["uncertain"] for r in rows) else 0.)

    def test_batched_opposite_transitions_and_equal_endpoints(self):
        frames = deepcopy(self.frames)
        groups = probe.refine(frames, self.measure)
        self.assertEqual([len(g) for g in groups], [8, 8])
        self.assertEqual(self.calls[:4], [(i, frames[i]["offsets"]) for i in (0, 1)]
                         + [(0, [-1.5, -1., -.5, 1.5, 2., 2.5]), (0, [-.75, 2.25])])
        self.assertEqual(self.calls[4], (0, [-.625, 2.125]))
        saved = deepcopy(groups)
        result = probe.verify_refinement(frames, groups)
        self.assertEqual(result[0], result[1])
        for pair, x, left in zip(result[0], (-.7, 2.1), (False, True)):
            self.assertIs(pair["uncertain"], False)
            self.assertIs(pair["left"], left)
            self.assertIs(pair["right"], not left)
            self.assertLess(pair["lo"], x)
            self.assertGreater(pair["hi"], x)
            self.assertEqual(pair["hi"]-pair["lo"], 2/256.)
        self.assertEqual(result[0][2], dict(left=False, right=False, lo=4, hi=5, uncertain=False))
        self.assertEqual((frames, groups), (self.frames, saved))

    def test_unknown_only_stops_affected_bracket(self):
        self.unknown = {(0, -2.), (0, 2.5), (1, 2.)}
        groups = probe.refine(self.frames, self.measure)
        self.assertEqual([len(g) for g in groups], [2, 8])
        self.assertEqual(groups[0][1]["spec"]["offsets"], [1.5, 2., 2.5])
        self.assertEqual(groups[1][2]["spec"]["offsets"], [-.75])
        a, b = probe.verify_refinement(self.frames, groups)
        self.assertEqual(a[0], dict(left=None, right=True, lo=-2, hi=0, uncertain=True))
        self.assertEqual(a[1], dict(left=True, right=False, lo=1, hi=3, uncertain=True))
        self.assertTrue(b[1]["uncertain"])
        self.assertFalse(b[0]["uncertain"])

    def test_frames_checked_before_measurement(self):
        for frames in (self.frames[:1], self.frames*5,
                       [self.frames[0], spec(offsets=[0, 1, 2])],
                       [self.frames[0], spec(offsets=[0, 2, 1, 3])],
                       [self.frames[0], spec(offsets=list(range(60)))]):
            with self.assertRaises(ValueError):
                probe.refine(frames, self.measure)
        self.assertFalse(self.calls)

    def test_replay_rejects_missing_extra_wrong_frame_and_wrong_midpoint(self):
        groups = probe.refine(self.frames, self.measure)
        for bad in (groups[:1], groups[::-1], [groups[0][:-1], groups[1]],
                    [groups[0]+[groups[0][-1]], groups[1]], [None, groups[1]]):
            with self.assertRaises(ValueError):
                probe.verify_refinement(self.frames, bad)
        for change in ("offset", "uncertain", "replay", "interval"):
            bad = deepcopy(groups)
            if change == "offset":
                bad[0][3]["spec"]["offsets"][0] += .01
                bad[0][3]["rows"][0]["offset"] += .01
            elif change == "uncertain":
                bad[0][1]["rows"][0].update(uncertain=True, reason="invalid_hit", error_mm=None)
                bad[0][1]["uncertain"] = True
            elif change == "replay":
                bad[0][2] = bad[0][1]
            else:
                bad[1][-1]["rows"][0]["intervals"] = [[2, 1]]
            with self.subTest(change=change), self.assertRaises(ValueError):
                probe.verify_refinement(self.frames, bad)
        self.unknown = {(0, -2), (0, 1)}
        partial = probe.refine(self.frames, self.measure)
        partial[0].append(groups[0][1])
        with self.assertRaises(ValueError):
            probe.verify_refinement(self.frames, partial)

    def test_measurement_errors_propagate(self):
        def failed(frame):
            if len(frame["offsets"]) == 2:
                raise RuntimeError("measurement unavailable")
            return self.measure(frame)
        with self.assertRaisesRegex(RuntimeError, "measurement unavailable"):
            probe.refine(self.frames, failed)
        with self.assertRaises(ValueError):
            probe.refine(self.frames, lambda frame: {})

    def test_hidden_extra_transitions_cannot_be_bisected_away(self):
        def island(frame):
            report = self.measure(frame)
            for row in report["rows"]:
                if row["offset"] == -1.5:
                    row["intervals"] = [[0, 2]]
            return report
        groups = probe.refine(self.frames, island)
        for result in probe.verify_refinement(self.frames, groups):
            self.assertEqual(result[0], dict(left=False, right=True, lo=-2, hi=0, uncertain=True))
            self.assertFalse(result[1]["uncertain"])

    def test_tangent_recovery_requires_monotone_independent_sides(self):
        for reason in ("tangent_or_boundary", "containment_mismatch", "ray_disagreement"):
            for cut in (-1.5, -1., -.5, -.625):
                def contact(frame):
                    report = self.measure(frame)
                    for row in report["rows"]:
                        x = row["offset"]
                        if x == cut:
                            row.update(uncertain=True, error_mm=None, reason=reason, intervals=[])
                            report["uncertain"] = True
                        elif x < 1:
                            row["intervals"] = [[0, 2]] if x > cut else []
                    if all(r["uncertain"] for r in report["rows"]):
                        report["max_error_mm"] = None
                    return report
                with self.subTest(reason=reason, cut=cut):
                    groups = probe.refine(self.frames, contact)
                    for g, result in zip(groups, probe.verify_refinement(self.frames, groups)):
                        xs = [row["offset"] for report in g for row in report["rows"]]
                        self.assertEqual(len(set(xs)), len(xs))
                        self.assertFalse(result[0]["uncertain"])
                        self.assertLess(result[0]["lo"], cut)
                        self.assertGreater(result[0]["hi"], cut)
                        self.assertLessEqual(result[0]["hi"]-result[0]["lo"], 2/256.)
                    if cut == -1.:
                        self.assertEqual(groups[0][2]["spec"]["offsets"], [-1.25, -.75])
                        bad = deepcopy(groups)
                        bad[0][2]["rows"][0]["intervals"] = [[0,2]]
                        with self.assertRaises(ValueError):
                            probe.verify_refinement(self.frames, bad)

    def test_wrong_witness_or_non_geometric_failure_stays_unknown(self):
        for reason in ("tangent_or_boundary", "hit_limit", "invalid_hit", "interval_limit"):
            def failed(frame):
                report = self.measure(frame)
                for row in report["rows"]:
                    if row["offset"] == -1.:
                        row.update(uncertain=True, error_mm=None, reason=reason, intervals=[])
                        report["uncertain"] = True
                return report
            groups = probe.refine(self.frames, failed)
            a = probe.verify_refinement(self.frames, groups)[0][0]
            self.assertTrue(a["uncertain"])
            self.assertEqual((a["lo"],a["hi"]), (-2.,0.))
            xs = [r["offset"] for data in groups[0] for r in data["rows"]]
            self.assertEqual(-1.25 in xs, reason == "tangent_or_boundary")

    def test_quarter_batch_limit(self):
        frames = [spec(offsets=list(range(62))), spec(offsets=[62, 63])]
        def repeat(frame):
            report = self.measure(frame)
            for row in report["rows"]:
                row["intervals"] = [[0, 2]] if row["offset"]%2 > .6 else []
            return report
        groups = probe.refine(frames, repeat)
        self.assertEqual([len(r["rows"]) for r in groups[0][:3]], [62, 64, 29])
        self.assertTrue(all(len(r["rows"]) <= 64 for g in groups for r in g))
        self.assertEqual(len(probe.verify_refinement(frames, groups)[0]), 31)

    def test_guard_frames_interleave_interior_and_exterior_samples(self):
        frame = spec(offsets=[-9, -7, -3, -2, 6, 7, 9, 20])
        saved = deepcopy(frame)
        batches = list(probe.guard_frames(frame))
        self.assertEqual(len(batches), 1)
        self.assertEqual(probe.validate(batches[0]), probe.validate(dict(frame,
            offsets=[-6., -5., -4., 0., 2., 4., 7.5, 8., 8.5])))
        self.assertEqual(frame, saved)
        for offsets in ([1, 2], [1, 2, 3], list(range(6)), list(range(68)), [0, 1., 1.0000000000000002, 2],
                        [0, 1, 1, 5], [1, 4, 3, 5], [2, 1, 3, 5]):
            with self.subTest(offsets=offsets), self.assertRaises(ValueError):
                list(probe.guard_frames(spec(offsets=offsets)))

    def test_guard_frames_full_budget_and_strict_order(self):
        for n in (2, 4, 22, 24, 30, 32):
            frame = spec(offsets=list(range(2*n)))
            batches = list(probe.guard_frames(frame))
            expected = [i+t for i in range(1, 2*n-1, 2) for t in (.25, .5, .75)]
            self.assertTrue(all(1 <= len(batch["offsets"]) <= 64 for batch in batches))
            self.assertEqual([x for batch in batches for x in batch["offsets"]], expected)
            if n == 32:
                self.assertEqual([len(b["offsets"]) for b in batches], [64, 29])
                self.assertEqual(len(expected), 93)

    def test_guarded_replay_preserves_edges_and_indeterminate_guards(self):
        frames = [dict(frame, offsets=[-2, 0, 1, 3]) for frame in self.frames]
        self.unknown = {(0, .5)}
        plain = probe.refine(frames, self.measure)
        groups = probe.guarded_refine(frames, self.measure)
        before = deepcopy(groups)
        self.assertEqual([group["edges"] for group in groups], plain)
        self.assertTrue(all(set(group) == {"edges", "guards"} for group in groups))
        observations, rows = probe.verify_guarded(frames, groups)
        self.assertEqual(observations, probe.verify_refinement(frames, plain))
        self.assertEqual(rows, [g["guards"][0]["rows"] for g in groups])
        self.assertEqual([r["offset"] for r in rows[0]], [.25, .5, .75])
        self.assertTrue(rows[0][1]["uncertain"])
        self.assertEqual(rows[0][1]["reason"], "unresolved_gap")
        self.assertFalse(rows[1][1]["uncertain"])
        self.assertEqual(groups, before)

    def test_guarded_largest_combined_request_rejects_mixed_or_missing_batches(self):
        frames = [spec(offsets=list(range(60))), spec(offsets=[60, 61, 62, 63])]
        groups = probe.guarded_refine(frames, self.measure)
        edges, rows = probe.verify_guarded(frames, groups)
        self.assertEqual([len(x) for x in edges], [30, 2])
        self.assertEqual([len(x) for x in rows], [87, 3])
        self.assertEqual(rows[0], [r for g in groups[0]["guards"] for r in g["rows"]])
        for key in ("edges", "guards"):
            for mode in ("missing", "empty", "short", "extra", "swapped"):
                with self.subTest(key=key, mode=mode):
                    bad = deepcopy(groups)
                    if mode == "missing":
                        del bad[0][key]
                    elif mode == "empty":
                        bad[0][key] = []
                    elif mode == "short":
                        bad[0][key].pop()
                    elif mode == "extra":
                        bad[0][key].append(bad[0][key][-1])
                    else:
                        bad[0][key], bad[1][key] = bad[1][key], bad[0][key]
                    with self.assertRaises(ValueError):
                        probe.verify_guarded(frames, bad)
        for mode in ("extra_key", "reverse", "offset", "axis", "reason", "summary"):
            with self.subTest(mode=mode):
                bad = deepcopy(groups)
                report = bad[0]["guards"][-1]
                if mode == "extra_key":
                    bad[0]["verified"] = True
                elif mode == "reverse":
                    bad[0]["guards"].reverse()
                elif mode == "offset":
                    # Internally consistent, but measured on a different guard ray.
                    report["spec"]["offsets"][-1] += .01
                    report["rows"][-1]["offset"] += .01
                elif mode == "axis":
                    report["spec"]["axis"] = [-1., 0., 0.]
                elif mode == "reason":
                    report["rows"][-1]["reason"] = "fake"
                else:
                    report["max_error_mm"] = .00001
                with self.assertRaises(ValueError):
                    probe.verify_guarded(frames, bad)
        for invalid in (None, groups[:1], groups + [groups[0]], [None, groups[1]]):
            with self.assertRaises(ValueError):
                probe.verify_guarded(frames, invalid)


class RayNormalScale(TestCase):
    def trace(self, normal):
        hit = NS(HitBody=7, HitFace=11, HitPoint=[0., 0., 0.], HitNormal=normal)
        m = NS(TraceARay=lambda *args: (1, [hit]))
        return probe._trace(m, 7, [0., 0., 0.], [1., 0., 0.], -1., 1, None, {})

    def test_angle_independent_of_finite_normal_length(self):
        for scale in (1e-250, 1., 100., 1e250):
            with self.subTest(scale=scale):
                self.assertRaisesRegex(probe._Ambiguous, "tangent_or_boundary",
                                       self.trace, [1e-8*scale, scale, 0.])
                self.trace([-1e-6*scale, scale, 0.])

    def test_zero_and_nonfinite_normals(self):
        for v in (0., float("inf"), -float("inf"), float("nan")):
            with self.subTest(x=v):
                self.assertRaisesRegex(probe._Ambiguous, "invalid_hit", self.trace, [v, 0., 0.])


class TransversePlan(TestCase):
    def test_signed_frame_anchor_and_shared_depths(self):
        frame = spec(axis=[0,0,-1], up=[-3,4,0], offsets=[-3,-1,2,5])
        obs = [dict(left=False,right=True,lo=-2,hi=-1.5,uncertain=True),
               dict(left=True,right=False,lo=3,hi=4,uncertain=True)]
        reports = [dict(rows=[dict(offset=x,uncertain=False,intervals=[[-8,-4],[2,3]])])
                   for x in (-1.5,3)]
        result, links = probe.cross_plan(frame, obs, reports)
        self.assertEqual(result,dict(origin=[5,0,0],axis=[-.6,.8,0],up=[0,0,-1],offsets=[-7,-5]))
        self.assertEqual(links,[(0,-1.5,-7),(0,-1.5,-5),(1,3,-7),(1,3,-5)])
        with self.assertRaises(ValueError):
            probe.cross_plan(frame, obs, reports[:1])
        reports[0]["rows"][0]["uncertain"] = True
        with self.assertRaises(ValueError):
            probe.cross_plan(frame, obs, reports)

    def test_no_inference_or_unsafe_depths(self):
        frame = spec(offsets=[0,1])
        obs = dict(left=False,right=True,lo=0,hi=1,uncertain=True)
        for override in (dict(left=None),dict(right=False),dict(uncertain=False)):
            self.assertEqual(probe.cross_plan(frame,[dict(obs,**override)],[]),(None,[]))
        for span in ([0,.0005],[200000,200002]):
            report = dict(rows=[dict(offset=1,uncertain=False,intervals=[span])])
            self.assertEqual(probe.cross_plan(frame,[obs],[report]),(None,[]))
        with self.assertRaises(ValueError):
            probe.cross_plan(frame,[],[])
