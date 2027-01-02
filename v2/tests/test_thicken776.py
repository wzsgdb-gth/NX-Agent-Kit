# SPDX-License-Identifier: LicenseRef-NXAK-Personal-1.1
"""Analytic checks for offset Jacobians and rollback. No CAD needed."""
import math
import unittest
from types import SimpleNamespace as NS
from unittest.mock import Mock, patch

import thicken776 as thicken


def plane():
    return dict(surface=dict(poles=[[[x, y, 3*x/4] for x in (0, 4)] for y in (0, 10)]),
                direction="positive", thickness=2)


def cylinder():
    return dict(surface=dict(poles=[[[10, 0, z], [10, 10, z], [0, 10, z]] for z in (0, 20)],
                             weights=[[1, math.sqrt(.5), 1]]*2),
                direction="negative", thickness=1)


class ThickeningTests(unittest.TestCase):
    def test_tilted_plane(self):
        self.assertAlmostEqual(thicken.volume(plane()), 100.)
        self.assertAlmostEqual(thicken.volume(dict(plane(), direction="negative")), 100.)

    def test_exact_quarter_annuli(self):
        self.assertAlmostEqual(thicken.volume(cylinder()), 5*math.pi*(100-81))
        self.assertAlmostEqual(thicken.volume(dict(cylinder(), direction="positive")),
                               5*math.pi*(121-100))

    def test_reject_focal_fold(self):
        with self.assertRaisesRegex(ValueError, "focal"):
            thicken.volume(dict(cylinder(), thickness=10.))

    def test_degenerate_normal(self):
        p = dict(plane(), surface=dict(poles=[[[x+y, 0, 0] for x in (0, 4)] for y in (0, 10)]))
        with self.assertRaisesRegex(ValueError, "normal"):
            thicken.volume(p)

    def test_serialized_report(self):
        p = cylinder()
        v = 95*math.pi
        proof = dict(kind="surface_thicken", verified=True, associative=True, solid=True,
                     direction="negative", thickness_mm=1., samples=9,
                     max_thickness_error_mm=1.e-9, volume_mm3=v, expected_mm3=v,
                     source=dict(samples=35, max_error_mm=0.))
        self.assertIs(thicken.check_report(p, proof), proof)
        for bad in (dict(samples=9.), dict(samples=True), dict(kind="surface_patch"),
                    dict(direction="positive"), dict(verified=1), dict(associative=False),
                    dict(source=None), dict(source=dict(samples=35., max_error_mm=0.)),
                    dict(source=dict(samples=34, max_error_mm=0.)),
                    dict(source=dict(samples=35, max_error_mm=.001)),
                    dict(thickness_mm=True), dict(thickness_mm=1.1), dict(volume_mm3=v+1),
                    dict(volume_mm3=float("nan")), dict(expected_mm3=float("inf")),
                    dict(expected_mm3=0), dict(max_thickness_error_mm=-1),
                    dict(max_thickness_error_mm=.002), dict(extra_field="x")):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                thicken.check_report(p, dict(proof, **bad))

    def test_invalid_fields(self):
        for changes in (dict(direction="z"), dict(direction=1), dict(thickness=True),
                        dict(thickness=float("nan")), dict(thickness=-.1), dict(thickness=0),
                        dict(file="bad"), dict(surface=dict(degree_u=1, poles=[
                            [[x, y, 0] for x in (0, 1, 2)] for y in (0, 4)]))):
            with self.assertRaises(ValueError):
                thicken.validate(dict(plane(), **changes))

    def test_rollback_if_readback_fails(self):
        part = Mock()
        sheet = Mock()
        sheet.GetFaces.return_value = [Mock()]
        part.Bodies = [sheet]
        session, nx = Mock(), Mock()
        session.Parts.Work = part
        session.SetUndoMark.return_value = 42
        with patch.object(thicken.surface, "_context", return_value=(part, Mock())), \
                patch.object(thicken.surface, "verify"), patch.object(thicken, "_reverse"), \
                patch.object(thicken, "verify", side_effect=ValueError("mismatch")):
            with self.assertRaisesRegex(ValueError, "mismatch"):
                thicken.apply(nx, session, plane())
        session.UndoToMark.assert_called_once_with(42, None)
        session.DeleteUndoMark.assert_called_once_with(42, None)
        part.Features.CreateThickenBuilder.return_value.Destroy.assert_called_once_with()

    def test_spacing_rejects_mismatched_faces(self):
        fake = Mock()
        fake.AskFaceSelfIntersect.return_value = [0]
        fake.AskFaceParm.return_value = ([0., 0.], [0., 0., 0.])
        body = NS(GetFaces=lambda: [NS(Tag=i) for i in range(6)])
        with self.assertRaisesRegex(ValueError, "face"):
            thicken._distances(fake, body, thicken.validate(plane()))
