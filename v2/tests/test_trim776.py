# SPDX-License-Identifier: LicenseRef-NXAK-Personal-1.1
"""Exact subpatch, edge, report, and rollback checks. NX not required."""
from unittest import TestCase
from unittest.mock import Mock, patch

import surface776 as surface
import trim776 as trim


def net():
    return dict(poles=[[[2*i, j, i*j*.5] for i in range(6)] for j in range(4)],
                weights=[[1+i*.15+j*.13 for i in range(6)] for j in range(4)],
                degree_u=2, degree_v=2, knots_u=[0]*3+[.25, .25, .7]+[1]*3,
                knots_v=[0]*3+[.5]+[1]*3)


def spec(u=(.1, .9), v=(0., .75)):
    return dict(surface=net(), u=list(u), v=list(v))


class TrimTests(TestCase):
    def test_map_including_repeated_knots(self):
        for p in (spec(), spec((0., .25), (.5, 1.)), spec((.25, .7), (0., 1.)),
                  spec((.53, 1.), (.25, .5)), spec((0., 1.), (.2, .4))):
            patch = trim.extract(p)
            for u in (0., .32, .55, 1.):
                for v in (0., .1, .6, 1.):
                    source = surface.point(p["surface"], *trim._original_uv(p, u, v))
                    actual = surface.point(patch, u, v)
                    self.assertLess(surface._distance(source, actual), 1.e-11)

    def test_bezier_bilinear(self):
        sheet = dict(poles=[[[x, y, x*y] for x in (0, 5)] for y in (0, 4)])
        extracted = trim.extract(dict(surface=sheet, u=[.2, .8], v=[.25, .75]))
        self.assertEqual(extracted["poles"], [[[1, 1, 1], [4, 1, 4]], [[1, 3, 3], [4, 3, 12]]])

    def test_invalid_window(self):
        for changes in (dict(u=[0, 1], v=[0, 1]), dict(u=[0, 0]), dict(u=[0, .0001]),
                        dict(v=[1, .25]), dict(v=[-1, 1]), dict(u=[0, float("inf")]),
                        dict(u=[False, 1]), dict(extra="unsupported")):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                trim.validate(dict(spec(), **changes))

    def test_degenerate_surface(self):
        line = dict(poles=[[[x+y, 0, 0] for x in (0, 4)] for y in (0, 5)])
        with self.assertRaisesRegex(ValueError, "singular"):
            trim.validate(dict(spec(), surface=line))

    def test_report(self):
        p = spec()
        proof = dict(kind="surface_trim", verified=True, sheet=True, solid=False,
                     associative=False, u=p["u"], v=p["v"], edges=4, boundary_samples=64,
                     source=dict(samples=247, max_error_mm=0.), patch=dict(samples=247, max_error_mm=0.),
                     max_mapping_error_mm=0., max_edge_error_mm=0.)
        self.assertIs(trim.check_report(p, proof), proof)
        for changes in (dict(edges=3), dict(associative=True), dict(sheet=1),
                        dict(max_edge_error_mm=.1), dict(max_mapping_error_mm=float("nan")),
                        dict(v=[0, .9]), dict(source={}), dict(boundary_samples=60)):
            with self.assertRaises(ValueError):
                trim.check_report(p, dict(proof, **changes))

    def test_rollback(self):
        part, uf, session = Mock(), Mock(), Mock()
        session.Parts.Work = part
        session.SetUndoMark.return_value = 7
        part.Bodies = [Mock()]
        uf.ModlGeneral.CreateBsurf.return_value = (5, 1, 0)
        with patch.object(surface, "_context", return_value=(part, uf)), patch.object(surface, "verify"):
            with self.assertRaisesRegex(ValueError, "fixup"):
                trim.apply(Mock(), session, spec())
        session.UndoToMark.assert_called_once_with(7, None)
        session.DeleteUndoMark.assert_called_once_with(7, None)
