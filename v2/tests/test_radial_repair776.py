# SPDX-License-Identifier: LicenseRef-NXAK-Personal-1.1
"""Offline radial proposal checks with synthetic millimetre geometry."""
from copy import deepcopy
import math
import unittest

from radial_repair776 import suggest
from compound_drawing776 import compile_review


def fixture(round_stock=False):
    stock = (dict(op="cylinder", origin=[5, 0, 9], d=40, h=5, dir=[0, 0, -2]) if round_stock
             else dict(op="box", origin=[-15, -20, 4], l=40, w=40, h=5))
    steps = [stock] + [dict(op="cylinder", mode="subtract", origin=[x, 0, 4],
                            d=4, h=5) for x in (16, -5)]
    dims = [dict(id="thickness", value=5, refs=[[1, "h"]], estimated=False),
            dict(id="diameter", value=4, refs=[[2, "d"], [3, "d"]], estimated=False)]
    groups = [dict(id="b", center=[5, 0], diameter=20, phase_deg=0, kind="bore", tolerance_mm=.02,
                   members=[2, 3], estimated=False)]
    expected = ((400*math.pi if round_stock else 1600)-8*math.pi)*5
    sections = [dict(image_sha256="a"*64, tolerance_mm=.02,
                     spec=dict(origin=[0, y, 0], axis=[1, 0, 0], up=[0, 0, 1], offsets=[6]),
                     rows=[dict(offset=6, intervals=[[-11, 21]] if round_stock else [[-15, 25]],
                                estimated=False, evidence_id="S."+str(y))])
                for y in (-12, 12)]
    return dict(drawing=dict(title="Check", units="mm", dimensions=dims, radial_groups=groups),
                image_sha256="a"*64, section_matrix=sections,
                compound=dict(steps=steps, expected_mm3=expected))


class Repair(unittest.TestCase):
    def test_nominal_only_and_detached(self):
        for disk in (False, True):
            doc = fixture(disk)
            old = deepcopy(doc)
            with self.assertRaisesRegex(ValueError, "position error"):
                compile_review(doc)
            repair = suggest(doc)
            self.assertFalse(repair["submitted"])
            self.assertTrue(repair["requires_review"])
            self.assertEqual(repair["changes"], [dict(index=2, id="b", before=[16, 0],
                                                      after=[15, 0], distance_mm=1)])
            expected = deepcopy(doc)
            expected["compound"]["steps"][1]["origin"][0] = 15
            proposed = repair["candidate_document"]
            self.assertEqual(proposed, expected)
            compile_review(proposed)
            self.assertIsNone(suggest(proposed))
            proposed["section_matrix"].clear()
            self.assertEqual(doc, old)

    def test_downward_holes_and_multiple_errors(self):
        doc = fixture()
        doc["compound"]["steps"][2].update(origin=[-5, .2, 10], dir=[0, 0, -1], h=7)
        candidate = suggest(doc)
        self.assertEqual(len(candidate["changes"]), 2)
        self.assertEqual(candidate["candidate_document"]["compound"]["steps"][2]["origin"][2], 10)

    def test_only_confirmed_diameters_and_independent_volume(self):
        doc = fixture()
        steps = doc["compound"]["steps"]
        steps[1]["origin"][0] = 15
        steps[1]["d"], steps[2]["d"] = 3.8, 4.25
        before = deepcopy(doc)
        result = suggest(doc)
        self.assertEqual(doc,before)
        self.assertEqual([c["index"] for c in result["changes"]],[2,3])
        self.assertEqual([s["d"] for s in result["candidate_document"]["compound"]["steps"][1:]], [4,4])
        steps[1]["origin"][0] = 16
        self.assertIsNone(suggest(doc))
        steps[1]["origin"][0] = 15
        doc["compound"]["expected_mm3"] += .01
        self.assertIsNone(suggest(doc))

    def test_wrong_length_axis_or_step(self):
        for changes in (dict(h=4.999999), dict(dir=[1e-10, 0, 1]), dict(mode="unite"),
                        dict(origin=[16, 0, 4.01]), dict(origin=[16.00001, 0, 4]),
                        dict(origin=[15.01, 0, 4]), dict(origin=[16, 0, 8], dir=[0, 0, -1])):
            doc = fixture()
            doc["compound"]["steps"][1].update(changes)
            with self.subTest(changes=changes):
                self.assertIsNone(suggest(doc))

    def test_edges_before_and_after(self):
        for round_stock in (False, True):
            for x in (22.005, 24):
                doc = fixture(round_stock)
                doc["drawing"]["radial_groups"][0]["diameter"] = 36
                doc["compound"]["steps"][1]["origin"][0] = x
                doc["compound"]["steps"][2]["origin"][0] = -12.5
                self.assertIsNone(suggest(doc))

    def test_ungrouped_hole_collision_either_state(self):
        for x in (11, 20, 5):
            doc = fixture()
            doc["compound"]["steps"].append(dict(op="cylinder", mode="subtract", d=4, h=5, origin=[x, 0, 4]))
            doc["drawing"]["dimensions"][1]["refs"].append([4, "d"])
            doc["compound"]["expected_mm3"] -= 20*math.pi
            self.assertEqual(suggest(doc) is None, x != 5)

    def test_no_linked_edits_or_other_repairs(self):
        doc = fixture()
        doc["drawing"]["dimensions"].append(dict(id="X", value=16, estimated=False, refs=[[2, "origin", 0]]))
        self.assertIsNone(suggest(doc))
        doc = fixture()
        doc["compound"]["steps"].append(dict(op="symbolic_thread", origin=[16, 0, 4],
                                             axis=[0, 0, 1], internal=True, major=5, minor=4, pitch=1))
        doc["drawing"]["dimensions"][1]["refs"].append([4, "minor"])
        self.assertIsNone(suggest(doc))
        doc = fixture()
        doc["compound"]["expected_mm3"] += .01
        self.assertIsNone(suggest(doc))
        doc = fixture()
        doc["section_matrix"][0]["rows"][0]["estimated"] = True
        self.assertIsNone(suggest(doc))

    def test_hard_two_mm_limit(self):
        doc = fixture()
        doc["compound"]["steps"][0].update(l=100, origin=[-45, -20, 4])
        doc["compound"]["expected_mm3"] += 60*40*5
        for section in doc["section_matrix"]:
            section["rows"][0]["intervals"] = [[-45,55]]
        doc["drawing"]["radial_groups"][0]["diameter"] = 60
        doc["compound"]["steps"][1]["origin"][0] = 37.0001
        doc["compound"]["steps"][2]["origin"][0] = -25
        self.assertIsNone(suggest(doc))
        doc["compound"]["steps"][1]["origin"][0] = 37
        self.assertIsNotNone(suggest(doc))

    def test_bad_groups(self):
        for change in (dict(estimated=True), dict(extra=True), dict(members=[2, 2]),
                       dict(members=[1, 3]), dict(center=[5, False]), dict(phase_deg=math.nan),
                       dict(kind="flat"), dict(tolerance_mm=.5), dict(members=[2, 3.])):
            doc = fixture()
            doc["drawing"]["radial_groups"][0].update(change)
            self.assertIsNone(suggest(doc))
        self.assertIsNone(suggest(None))


class SectionGate(unittest.TestCase):
    def test_contradicting_bore_position_or_local_tolerance(self):
        from radial_repair776 import _check_sections
        doc = fixture()
        section = doc["section_matrix"][0]
        section["spec"]["origin"] = [0, 0, 0]
        row = section["rows"][0]
        row["intervals"] = [[-15,-7],[-3,14],[18,25]]
        _check_sections(doc)
        doc["compound"]["steps"][1]["origin"][0] = 15
        with self.assertRaises(ValueError):
            _check_sections(doc)
        row["intervals"] = [[-15,-7],[-3,13.02],[17,25]]
        _check_sections(doc)
        row["tolerance_mm"] = .019
        with self.assertRaises(ValueError):
            _check_sections(doc)

    def test_axial_passage_reverse_and_oblique(self):
        from radial_repair776 import _check_sections
        doc = fixture(True)
        section = doc["section_matrix"][0]
        section["spec"] = dict(origin=[16,0,12],axis=[0,0,-2],up=[0,-2,0],offsets=[0,5])
        section["rows"] = [dict(offset=x,intervals=spans,evidence_id=name,estimated=False)
                           for x,spans,name in ((0,[],"axis"),(5,[[3,8]],"wall"))]
        _check_sections(doc)
        section["spec"]["origin"][0] = 12
        with self.assertRaises(ValueError):
            _check_sections(doc)
        section["spec"] = dict(origin=[5,10,4],axis=[3,0,4],up=[0,1,0],offsets=[0])
        section["rows"] = [dict(offset=0,intervals=[[0,6.25]],evidence_id="angled",estimated=False)]
        _check_sections(doc)
        section["spec"]["axis"] = [-3,0,-4]
        section["rows"][0]["intervals"] = [[-6.25,0]]
        _check_sections(doc)

    def test_tangent_or_face_coincidence_never_counts_as_material(self):
        from radial_repair776 import _check_sections
        for y,z in ((2,6), (12,4), (20,6)):
            doc = fixture()
            section = doc["section_matrix"][0]
            section["spec"]["origin"] = [0,y,z-6]
            with self.subTest(y=y,z=z), self.assertRaises(ValueError):
                _check_sections(doc)
