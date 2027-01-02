# SPDX-License-Identifier: LicenseRef-NXAK-Personal-1.1
"""Synthetic constrained profile checks. No Siemens runtime required."""
from types import SimpleNamespace as NS
from unittest import TestCase
from unittest.mock import Mock, patch

import constrained776 as cp


def profile(**updates):
    p = dict(points=[[0, 0], [50, 0], [50, 15], [20, 15], [20, 40], [0, 40]], height=8)
    return dict(p, **updates)


class Orthogonal(TestCase):
    def test_area_regeneration_and_translation(self):
        p = profile()
        self.assertEqual(cp.volume(p), 10000)
        self.assertEqual(cp.volume(profile(points=list(reversed(p["points"])))), 10000)
        self.assertEqual(cp.volume(profile(points=[[x-800, y+150] for x, y in p["points"]])), 10000)
        q = profile(points=[[0, 0], [55, 0], [55, 16], [25, 16], [25, 45], [0, 45]], height=10)
        self.assertEqual(cp.volume(profile(regenerate=q)), 16050)
        self.assertEqual(cp._dimensions(q), {"nxak_side_01": 55, "nxak_side_02": 16,
                                            "nxak_side_03": 30, "nxak_side_04": 29,
                                            "nxak_height": 10})
        self.assertEqual(cp.validate(cp.validate(p)), p)

    def test_invalid_contour(self):
        for points in [
            [], [[0, 0]]*66, [[0, 0], [0, 1]], [[0], [0, 1], [1, 1], [1, 0]],
            [[0, 0], [0, 1], [1, 1], [1, 2]], [[0, 0], [0, 1], [1, 1], [1, True]],
            [[0, 0], [0, 1], [1, 1], [1, float("nan")]],
            [[0, 0], [10, 0], [10, 10], [5, 10], [5, -5], [0, -5]],
            [[0, 0], [10, 0], [10, 10], [5, 10], [5, .001], [0, .001]],
            [[0, 0], [10, 0], [10, 10], [1, 10], [1, 5], [0, 5], [0, 2], [0, 0]],
        ]:
            with self.subTest(points=points), self.assertRaises(ValueError):
                cp.volume(profile(points=points))

    def test_bounded_changes(self):
        for changes in [dict(height="8"), dict(height=0), dict(height=True), dict(extra={}),
                        dict(regenerate=profile()), dict(regenerate=profile(regenerate=profile())),
                        dict(regenerate=profile(points=list(reversed(profile()["points"])))),
                        dict(regenerate=profile(points=[[0, 0], [2, 0], [2, 2], [0, 2]]))]:
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                cp.validate(profile(**changes))

    def test_sketch_lines_are_order_independent(self):
        def pt(p):
            return NS(X=p[0], Y=p[1], Z=0.)

        lines = [NS(StartPoint=pt(a), EndPoint=pt(b)) for a, b in cp._pairs(profile()["points"])]
        sk = NS(GetAllGeometry=lambda: reversed(lines))
        cp._check_lines(sk, profile())
        lines[3].EndPoint.Y += .5
        with self.assertRaises(ValueError):
            cp._check_lines(sk, profile())

    def test_zero_dof_is_not_enough(self):
        nx = NS(Sketch=NS(Status=NS(WellConstrained=3, NotEvaluated=0)))
        for status in [(0, 0), (2, 0), (3, 1)]:
            with self.assertRaises(ValueError):
                cp._solved(nx, NS(GetStatus=lambda: status))
        sk = NS(GetStatus=Mock(side_effect=[(0, 0), (3, 0)]), CalculateStatus=Mock())
        cp._solved(nx, sk)
        sk.CalculateStatus.assert_called_once()

    def test_update_failure_rolls_back(self):
        p = profile(regenerate=profile(height=10))
        part = NS(Bodies=[], Sketches=[], Expressions=[NS(Name=k) for k in cp._dimensions(p)])
        nx = NS(Session=NS(MarkVisibility=NS(Invisible=0)))
        session = NS(SetUndoMark=Mock(return_value=123), UndoToMark=Mock(), DeleteUndoMark=Mock(),
                     UpdateManager=NS(DoUpdate=Mock(return_value=1)))
        with patch.object(cp, "_part", return_value=part), patch.object(cp, "_create"), \
                patch.object(cp, "verify"), self.assertRaisesRegex(RuntimeError, "rejected"):
            cp.apply(nx, session, p)
        session.UndoToMark.assert_called_once_with(123, None)
        session.DeleteUndoMark.assert_called_once_with(123, None)


class Oblique(TestCase):
    def test_trapezoid_driving_components_and_regeneration(self):
        p = profile(points=[[0, 0], [40, 0], [30, 20], [10, 20]], height=5)
        q = profile(points=[[0, 0], [50, 0], [35, 20], [15, 20]], height=6)
        self.assertEqual(cp.volume(p), 3000)
        self.assertEqual(cp.volume(dict(p, regenerate=q)), 4200)
        self.assertEqual(cp.validate(cp.validate(dict(p, regenerate=q))), dict(p, regenerate=q))
        self.assertEqual(cp._dimensions(p), dict(nxak_dx_01=40, nxak_dx_02=10, nxak_dy_02=20,
                                                  nxak_dx_03=20, nxak_height=5))
        self.assertEqual(cp._dimensions(q).keys(), cp._dimensions(p).keys())

    def test_slanted_closure_can_use_different_edges(self):
        p = profile(points=[[0, 0], [8, 0], [0, 3]], height=2)
        self.assertEqual(cp.volume(p), 24)
        self.assertEqual(cp._dimensions(p), dict(nxak_dx_01=8, nxak_dy_02=3, nxak_height=2))
        for xy, area in [([[0, 0], [0, 1], [1, 1]], .5),
                         ([[0, 0], [4, 3], [1, 7]], 12.5),
                         ([[0, 0], [6, 0], [6, 4], [3, 2], [0, 4]], 18)]:
            moved = [[x+80000, y-55000] for x, y in reversed(xy)]
            for points in (xy, moved):
                with self.subTest(points=points):
                    self.assertEqual(cp.volume(profile(points=points, height=3)), area*3)
                    drivers = list(cp._drivers(points))
                    for k in (0, 1):
                        nonzero = sum(a[k] != b[k] for a, b in cp._pairs(points))
                        self.assertEqual(sum(dim == k for _, dim, _, _ in drivers), nonzero-1)

    def test_nonadjacent_diagonal_touches_and_crossings(self):
        for xy in ([[0, 0], [4, 4], [4, 0], [0, 4]],
                   [[0, 0], [2, 2], [4, 4]],
                   [[0, 0], [10, 10], [0, 10], [5, 5]],
                   [[0, 0], [10, 10], [0, 10], [5, 5.005]],
                   [[0, 0], [10, .001], [3, 5]],
                   [[0, 0], [1, 1], [2, 2.001], [0, 4]]):
            with self.subTest(points=xy), self.assertRaises(ValueError):
                cp.validate(profile(points=xy))

    def test_regeneration_rejects_turn_flip_and_sign_change(self):
        p = profile(points=[[0, 0], [5, 0], [2, 2], [0, 5]])
        for xy in ([[0, 0], [5, 0], [3, 3], [0, 5]],
                   [[0, 0], [5, 0], [6, 2], [0, 5]]):
            cp.validate(profile(points=xy))
            with self.assertRaisesRegex(ValueError, "regeneration"):
                cp.validate(dict(p, regenerate=profile(points=xy)))

    def test_constraint_counts_match_mixed_and_inclined_segments(self):
        counts = dict(Coincident=4, Fixed=1, Horizontal=2, Vertical=0,
                      HorizontalDim=3, VerticalDim=1)
        nx = NS(Sketch=NS(ConstraintClass=NS(Any=1), ConstraintType=NS(**{k:k for k in counts}),
                          Status=NS(WellConstrained=3, NotEvaluated=0)))
        sk = NS(GetStatus=lambda: (3, 0), GetAllConstraintsOfType=lambda _, k: range(counts[k]))
        xy = [[0, 0], [40, 0], [30, 20], [10, 20]]
        self.assertEqual(cp._check_constraints(nx, sk, xy), counts)
        counts["HorizontalDim"] -= 1
        with self.assertRaisesRegex(ValueError, "HorizontalDim"):
            cp._check_constraints(nx, sk, xy)


class PrismChecks(TestCase):
    def setUp(self):
        self.nx = NS(Edge=NS(EdgeType=NS(Linear=1)))
        self.uf = NS(Modeling=NS(AskFaceData=Mock(return_value=(22,))))
        self.p = dict(points=[[0, 0], [50, 0], [30, 20], [10, 20]], height=6)

    def body(self, p):
        pts = p["points"]
        n = len(pts)
        lower = [NS(X=x, Y=y, Z=0.) for x, y in pts]
        upper = [NS(X=x, Y=y, Z=p["height"]) for x, y in pts]
        pairs = cp._pairs(lower)+cp._pairs(upper)+list(zip(lower, upper))
        edges = [NS(Tag=i, SolidEdgeType=1, GetVertices=lambda a=a, b=b: (b, a))
                 for i, (a, b) in enumerate(pairs)]
        loops = [edges[:n], edges[n:2*n]]
        for i in range(n):
            loops.append([edges[i], edges[n+i], edges[2*n+i], edges[2*n+(i+1)%n]])
        faces = [NS(Tag=i, GetEdges=lambda loop=loop: list(reversed(loop)))
                 for i, loop in enumerate(loops)]
        return NS(IsSolidBody=True, GetEdges=lambda: list(reversed(edges)),
                  GetFaces=lambda: list(reversed(faces)), edges=edges, faces=faces)

    def test_unordered_faces_and_reversed_edges(self):
        for p in (self.p, profile(), profile(points=[[0, 0], [4, 3], [1, 7]]),
                  profile(points=[[0, 0], [6, 0], [6, 4], [3, 2], [0, 4]])):
            cp._check_prism(self.nx, self.uf, self.body(p), p)

    def test_equal_volume_mirrored_solid_rejected_on_reopen(self):
        other = dict(self.p, points=[[0, 0], [50, 0], [40, 20], [20, 20]])
        self.assertEqual(cp.volume(other), cp.volume(self.p))
        part = NS(Sketches=[Mock()], Bodies=[self.body(other)])
        self.nx.UF = NS(UFSession=NS(GetUFSession=lambda: self.uf))
        reading = dict(volume_mm3=4200., bounds_mm=[0, 0, 0, 50, 20, 6])
        with patch.object(cp, "_part", return_value=part), patch.object(cp, "_check_lines"), \
                patch.object(cp, "_check_association"), patch.object(cp, "_check_constraints"), \
                patch.object(cp.solid_ops, "measure", return_value=reading):
            with self.assertRaisesRegex(ValueError, "prism vertex"):
                cp.verify(self.nx, None, self.p)
            self.assertFalse(cp.verify(self.nx, None, self.p, check_volume=False)["prism_checked"])
            part.Bodies = [self.body(self.p)]
            self.assertTrue(cp.verify(self.nx, None, self.p)["prism_checked"])

    def test_partial_duplicate_curved_or_nonfinite_geometry(self):
        for change in (lambda b: b.edges.pop(),
                       lambda b: b.edges.__setitem__(0, b.edges[1]),
                       lambda b: setattr(b.edges[1], "SolidEdgeType", 2),
                       lambda b: setattr(b.edges[0].GetVertices()[0], "Y", float("nan")),
                       lambda b: setattr(b.faces[0], "GetEdges", b.faces[1].GetEdges),
                       lambda b: setattr(b.faces[0], "GetEdges", lambda: [b.edges[0]])):
            body = self.body(self.p)
            change(body)
            with self.assertRaises(ValueError):
                cp._check_prism(self.nx, self.uf, body, self.p)
        self.uf.Modeling.AskFaceData.return_value = (16,)
        with self.assertRaisesRegex(ValueError, "planar"):
            cp._check_prism(self.nx, self.uf, self.body(self.p), self.p)
