# SPDX-License-Identifier: LicenseRef-NXAK-Personal-1.1
"""Independent sheet geometry and rollback checks; NX not required."""
import math
from types import SimpleNamespace as NS
from unittest import TestCase
from unittest.mock import Mock, patch

import surface776 as surface


def arc():
    return dict(poles=[[[1, 0, z], [1, 1, z], [0, 1, z]] for z in [0, 5]],
                weights=[[1, math.sqrt(.5), 1] for _ in range(2)])


class SurfaceTests(TestCase):
    def test_sheet_proof_not_solid_volume(self):
        import background_shapes
        req = dict(shape="surface_patch", params=arc())
        self.assertIsNone(background_shapes.recipe(req)[2])
        proof = dict(kind="surface_patch", form="bezier", verified=True, rational=True,
                     sheet=True, solid=False, self_intersection=False, samples=35, max_error_mm=.00001)
        self.assertEqual(surface.check_report(arc(), proof), proof)
        for change in [dict(samples=34),dict(sheet=1),dict(rational=False),dict(solid=True),
                       dict(max_error_mm=.001),dict(max_error_mm=float("nan")),dict(self_intersection=True)]:
            with self.assertRaises(ValueError):
                surface.check_report(arc(), dict(proof, **change))

    def test_rational_quarter_cylinder(self):
        for u in [0, .2, .5, .8, 1]:
            x, y, z = surface.point(arc(), u, .6)
            self.assertAlmostEqual(x*x+y*y, 1.)
            self.assertAlmostEqual(z, 3.)
        self.assertAlmostEqual(surface.point(arc(), .5, .5)[0], math.sqrt(.5))

    def test_nonuniform_linear(self):
        spec = dict(poles=[[[x, y, 0] for x in [0, 2, 10]] for y in [0, 4]],
                    degree_u=1, knots_u=[0, 0, .5, 1, 1])
        self.assertEqual(surface.point(spec, .25, .5), [1., 2., 0.])
        self.assertEqual(surface.point(spec, .5, .5), [2., 2., 0.])
        self.assertEqual(surface.point(spec, .75, .5), [6., 2., 0.])
        self.assertEqual(surface.point(spec, 1., 1.), [10., 4., 0.])

    def test_bad_input(self):
        for changes in (dict(poles=[[]]), dict(degree_v=True), dict(degree_u=3),
                        dict(knots_u=[0, 0, 0, .99, 1, 1]), dict(weights=[]),
                        dict(weights=[[1, 0, 1]]*2), dict(weights=[[1, 1, float("nan")]]*2),
                        dict(poles=[[[0, 0, 0]]*3]*2), dict(script="x")):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                surface.validate(dict(arc(), **changes))
        for u in [-.1, 1.5, "0.3", True, float("nan")]:
            with self.assertRaises(ValueError):
                surface.point(arc(), u, 1)

    def test_knot_multiplicity(self):
        spec = dict(poles=[[[x, y, 1] for x in range(6)] for y in [0, 2]], degree_u=2)
        for mids in [(0., .2, .4), (.5, .5, .5), (.4, .2, .6), (.2, .20001, .6)]:
            with self.assertRaises(ValueError):
                surface.validate(dict(spec, knots_u=[0]*3+list(mids)+[1]*3))
        p = surface.validate(dict(spec, knots_u=[0]*3+[.3, .3, .6]+[1]*3))
        self.assertAlmostEqual(surface.point(p, .3, .4)[0], 2.)

    def test_probe_rejects_wrong_geometry(self):
        p = surface.validate(arc())
        m = NS(AskFaceProps=lambda tag, uv: ([0, 0, 0],), AskPointContainment=lambda *args: 1)
        with self.assertRaises(ValueError):
            surface._inspect(m, 1, p)

    def test_homogeneous_poles_and_reject_fixups(self):
        part = NS(Tag=12, Bodies=[], Features=[])
        nx = NS(Session=NS(MarkVisibility=NS(Invisible=0)))
        session = Mock()
        session.SetUndoMark.return_value = 99
        session.Parts.Work = part
        uf = Mock()
        uf.ModlGeneral.CreateBsurf.return_value = (1, 0, 1)
        with patch.object(surface, "_context", return_value=(part, uf)):
            with self.assertRaises(ValueError):
                surface.apply(nx, session, arc())
        packed = uf.ModlGeneral.CreateBsurf.call_args.args[-1]
        self.assertEqual(packed[4:8], [math.sqrt(.5), math.sqrt(.5), 0, math.sqrt(.5)])
        session.UndoToMark.assert_called_once_with(99, None)
        session.DeleteUndoMark.assert_called_once_with(99, None)
