# SPDX-License-Identifier: LicenseRef-NXAK-Personal-1.1
"""Offline tests for native single-through-hole healing."""
import math
from types import SimpleNamespace as NS
from unittest import TestCase
from unittest.mock import Mock, patch

import delete_face776 as heal


def spec(**changes):
    return dict(dict(origin=[40, 30, 20], axis=[0, 0, -3], depth=20, diameter=10,
                     before_mm3=144000-500*math.pi, after_mm3=144000), **changes)


def fixture():
    top, bottom = NS(Tag=1), NS(Tag=2)
    wall = NS(Tag=3)
    rims = [NS(Tag=i, GetFaces=lambda face=f: [face, wall]) for i, f in enumerate((top, bottom))]
    wall.GetEdges = lambda: rims
    body = NS(Tag=4, GetFaces=lambda: [top, bottom, wall])
    data = {1: (22, [], [0, 0, 1], [], 0, 0, 1), 2: (22, [], [0, 0, -1], [], 0, 0, 1),
            3: (16, [], [0, 0, 1], [], 5, 0, -1)}
    uf = NS(Modeling=NS(AskFaceData=data.get))
    return body, uf, data, wall, rims


def centre(nx, uf, edge, radius, axis):
    return [40, 30, 0 if edge.Tag else 20]


class DeleteFace(TestCase):
    def test_contract_and_volume(self):
        p = heal.validate(spec())
        self.assertEqual(p["axis"], [0., 0., -1.])
        self.assertEqual(heal._end(p), [40., 30., 0.])
        self.assertAlmostEqual(heal._delta(p), 500*math.pi)
        for update in [dict(axis=[0]*3), dict(origin=[True, 1, 2]), dict(depth=-1),
                       dict(diameter=0), dict(diameter=11), dict(after_mm3=1),
                       dict(before_mm3=float("inf")), dict(after_mm3=True), dict(filename="x")]:
            with self.subTest(update=update), self.assertRaises(ValueError):
                heal.validate(spec(**update))

    def test_only_complete_two_rim_through_hole(self):
        body, uf, data, wall, rims = fixture()
        p = heal.validate(spec())
        with patch.object(heal, "_centre", side_effect=centre):
            chosen, measurements = heal._select(None, uf, body, p)
            self.assertIs(chosen, wall)
            self.assertEqual(measurements, [40, 30, 20, 40, 30, 0, 10])
            with self.assertRaises(ValueError):
                heal._select(None, uf, body, dict(p, origin=[41, 30, 20]))
            data[2][2][2] = 1
            with self.assertRaises(ValueError):
                heal._select(None, uf, body, p)
            data[2][2][2] = -1
            rims.pop()
            with self.assertRaises(ValueError):
                heal._select(None, uf, body, p)

    def test_fill_requires_solid_core_and_both_planar_ends(self):
        body, uf, *_ = fixture()
        p = heal.validate(spec())
        uf.Modeling.AskPointContainment = lambda pt, tag: 2
        heal._probe(uf.Modeling, body, p, False)
        with self.assertRaises(ValueError):
            heal._probe(uf.Modeling, body, p, True)

        def healed(pt, tag):
            z = pt[2]
            return 3 if z in (0, 20) else 1 if 0 < z < 20 else 2

        uf.Modeling.AskPointContainment = healed
        heal._probe(uf.Modeling, body, p, True)
        with self.assertRaises(ValueError):
            heal._probe(uf.Modeling, body, p, False)
        uf.Modeling.AskPointContainment = lambda pt, tag: 2 if pt[2] == 10 else healed(pt, tag)
        with self.assertRaises(ValueError):
            heal._probe(uf.Modeling, body, p, True)

    def test_bad_topology_rolls_back(self):
        body, uf, _, wall, _ = fixture()
        nx, part = NS(Session=NS(MarkVisibility=NS(Invisible=0))), NS(Tag=5)
        s = NS(Parts=NS(Work=part), SetUndoMark=Mock(return_value=9),
               UndoToMark=Mock(), DeleteUndoMark=Mock())
        before = dict(volume_mm3=spec()["before_mm3"], face_count=7, edge_count=14)
        after = dict(volume_mm3=144000, face_count=7, edge_count=12)
        with patch.object(heal.copy_edit, "_context", return_value=(part, body, uf)), \
                patch.object(heal, "_select", return_value=(wall, [])), patch.object(heal, "_probe"), \
                patch.object(heal.solid_ops, "measure", return_value=before), patch.object(heal, "_create"), \
                patch.object(heal, "_verify", return_value=({}, after)), self.assertRaisesRegex(ValueError, "geometry"):
            heal.apply(nx, s, spec())
        s.UndoToMark.assert_called_once_with(9, None)
        s.DeleteUndoMark.assert_called_once_with(9, None)


class CopyProof(TestCase):
    def test_heal_requires_matching_request_and_verified_copy(self):
        import background as bg
        params = dict(heal=spec(),source_task_id="1"*32,source_sha256="a"*64)
        req = dict(shape="heal_hole",params=params)
        self.assertEqual(bg.shapes.recipe(req)[2],144000)
        for bad in (dict(shape="face_offset"),dict(params=dict(params,offset=spec())),
                    dict(params=dict(params,source_task_id="../"))):
            with self.assertRaises(ValueError):
                bg.shapes.recipe(dict(req,**bad))
        report = dict(verified=True,native_type="DELETE FACE",hole_removed=True,diameter=10.,depth=20.,
                      volume_mm3=144000.,after_mm3=144000.)
        receipt = dict(heal=report,volume_mm3=144000.,edited_sha256="b"*64)
        self.assertTrue(bg._direct_proof(params,receipt,"b"*64)["reopened"])
        for changed in (dict(depth=30),dict(verified=1),dict(hole_removed=False),dict(diameter=9)):
            with self.assertRaises(ValueError):
                bg._direct_proof(params,dict(receipt,heal=dict(report,**changed)),"b"*64)
