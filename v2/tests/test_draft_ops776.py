# SPDX-License-Identifier: LicenseRef-NXAK-Personal-1.1
"""Synthetic geometry checks for signed planar face drafts."""
import math
from types import SimpleNamespace as NS
from unittest import TestCase
from unittest.mock import Mock, patch

import draft_ops776 as draft


def selector(x=40):
    return dict(point=[x, 15, 10], normal=[1 if x else -1, 0, 0])


def spec(**overrides):
    return dict({"origin": [5, 4, 2], "axis": [0, 0, 2], "angle": 5,
                 "faces": [selector()]}, **overrides)


class FaceDraft(TestCase):
    def test_validation(self):
        p = draft.validate(spec())
        self.assertEqual(p["axis"], [0., 0., 1.])
        for bad in (spec(faces=[]), spec(faces=[selector()]*2), spec(faces=[selector()]*33),
                    spec(angle=float("nan")), spec(angle=False), spec(angle=0), spec(angle="5"),
                    spec(angle=80), spec(axis=[0, 0, 0]), spec(axis=[1, 1, 1]), spec(script="oops"),
                    spec(faces=[dict(selector(), normal=[0, 1, 1])]),
                    spec(faces=[dict(selector(), point=[0, float("inf"), 2])])):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                draft.validate(bad)

    def test_target_signed_angle_and_neutral_plane(self):
        for sign in (-1, 1):
            p = draft.validate(spec(angle=sign*45))
            right = draft._target(p, selector())
            left = draft._target(p, selector(0))
            self.assertAlmostEqual(right["point"][0], 40-8*sign)
            self.assertAlmostEqual(left["point"][0], 8*sign)
            self.assertAlmostEqual(right["normal"][2], sign/math.sqrt(2))
            self.assertAlmostEqual(left["normal"][0], -1/math.sqrt(2))
            at_plane = dict(selector(), point=[40, 15, 2])
            self.assertEqual(draft._target(p, at_plane)["point"], at_plane["point"])

    def test_face_selector_rejects_aliases_and_wrong_material_side(self):
        face = NS(Tag=1)
        body = NS(Tag=2, GetFaces=lambda: [face])
        m = NS(AskFaceData=lambda tag: (22, [40, 0, 0], [1, 0, 0], [], 0, 0, 1),
               AskPointContainment=lambda point, tag: 1 if tag == 1 or point[0] < 40 else 2)
        self.assertEqual(draft._select(m, body, [selector()]), [1])
        for bad in ([selector(), dict(selector(), point=[40, 5, 8])], [selector(15)],
                    [dict(selector(), normal=[-1, 0, 0])]):
            with self.assertRaises(ValueError):
                draft._select(m, body, bad)

    def test_verify_postconditions(self):
        feature = NS(Tag=3, FeatureType="TAPER", Suppressed=False, GetFaces=lambda: [NS(Tag=1)],
                     GetExpressions=lambda: [NS(Name="p8", Value=5)])
        model = NS(AskFeatDirection=lambda tag: ([0, 0, 1], []), AskFeatLocation=lambda tag: [0, 0, 2])
        uf = NS(Modeling=model, ModlFeatures=NS(AskTaperParms=lambda tag, mode: "p8=5"))
        ctx = (NS(Features=[feature]), NS(), uf)
        with patch.object(draft, "_context", return_value=ctx), patch.object(draft, "_select", return_value=[1]):
            self.assertTrue(draft.verify(None, None, spec())["verified"])
            for wrong in (spec(origin=[5, 4, 3]), spec(angle=-5), spec(axis=[0, 0, -1])):
                with self.assertRaises(ValueError):
                    draft.verify(None, None, wrong)
            feature.Suppressed = True
            with self.assertRaises(ValueError):
                draft.verify(None, None, spec())

    def test_rollback(self):
        nx = NS(Session=NS(MarkVisibility=NS(Invisible=0)))
        part = NS(Tag=42)
        session = NS(Parts=NS(Work=part), SetUndoMark=Mock(return_value=7),
                     UndoToMark=Mock(), DeleteUndoMark=Mock())
        uf = NS(Modeling=NS(), ModlFeatures=NS(CreateFaceTaper=Mock(return_value=11)))
        with patch.object(draft, "_context", return_value=(part, NS(), uf)), \
             patch.object(draft, "_select", return_value=[1]), \
             patch.object(draft.solid_ops, "measure", return_value={}), \
             patch.object(draft, "verify", side_effect=ValueError("lost plane")), \
             self.assertRaisesRegex(ValueError, "lost plane"):
            draft.apply(nx, session, spec())
        session.UndoToMark.assert_called_once_with(7, None)
        session.DeleteUndoMark.assert_called_once_with(7, None)
