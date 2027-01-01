# SPDX-License-Identifier: LicenseRef-NXAK-Personal-1.1
import math
import unittest

import angled775
import csharp774


class AngledPart(unittest.TestCase):
    def setUp(self):
        self.doc = dict(drawing=dict(title="Bracket",units="mm",views=["Top"],
                                  dimensions=dict(thickness=dict(view="Top",mm=12,source="marked")),
                                  assumptions=[],unresolved=[]),target=dict(size_mm=[80,48,12]),
                     angled=dict(vertices=[[0,0],[80,0],[80,32],[56,48],[32,48],[32,36],[0,36]],
                                 distance="$thickness",holes=[dict(bottom=[20,15],top=[26,18],diameter=6)]))
        self.spec = self.doc["angled"]
        self.hole = self.spec["holes"][0]
        self.blank = 12*(80*48 - 32*12 - 24*16/2)
        self.evidence = dict(body_count=1,bounds_mm=[0,0,0,80,48,12],
                             volume_mm3=self.blank-9*math.pi*math.sqrt(189),
                             holes=[dict(point=[23,16.5,6], direction=[-2,-1,-4],
                                         diameter=6,start_z=0,end_z=12)])

    def test_compound(self):
        result = angled775.candidate(self.doc)
        self.assertFalse(result["submitted"] or result["execution_verified"])
        self.assertAlmostEqual(result["predicted"]["volume_mm3"],self.evidence["volume_mm3"])
        args = result["submit_arguments"]
        self.assertEqual(args["shape"],"compound")
        csharp774.validate(args)
        cut = args["params"]["steps"][1]
        self.assertEqual(cut["mode"],"subtract")
        edge = 3*math.hypot(*cut["dir"][:2])
        self.assertLess(cut["origin"][2]+edge,0)
        self.assertGreater(cut["origin"][2]+cut["h"]*cut["dir"][2]-edge,12)
        report = angled775.verify(self.doc,self.evidence)
        self.assertTrue(report["verified"],report)
        self.assertFalse(report["image_verified"])

    def test_no_holes(self):
        del self.spec["holes"]
        args = angled775.candidate(self.doc)["submit_arguments"]
        self.assertEqual(args["shape"],"extrude")
        self.assertEqual(args["params"]["vertices"],self.spec["vertices"])
        csharp774.validate(args)
        self.evidence.update(holes=[],volume_mm3=self.blank)
        self.assertTrue(angled775.verify(self.doc,self.evidence)["ok"])

    def test_vertical_and_angled_reordered(self):
        self.spec["holes"].append(dict(top=[53,20],bottom=[53,20],diameter=4))
        self.evidence["holes"].insert(0,dict(point=[53,20,0],direction=[0,0,1],
                                             diameter=4,start_z=0,end_z=12))
        self.evidence["volume_mm3"] -= 48*math.pi
        self.assertTrue(angled775.verify(self.doc,self.evidence)["ok"])

    def test_intermediate_concave_breach(self):
        self.spec["vertices"] = [[0,0],[80,0],[80,48],[50,48],[50,20],[30,20],[30,48],[0,48]]
        self.hole.update(bottom=[15,36],top=[65,36],diameter=4)
        with self.assertRaisesRegex(ValueError,"ellipse"):
            angled775.candidate(self.doc)

    def test_sloped_ellipse_exits_despite_interior_axis(self):
        self.hole.update(bottom=[4,15],top=[22,15])
        with self.assertRaisesRegex(ValueError,"ellipse"):
            angled775.candidate(self.doc)

    def test_crossing_drills(self):
        self.spec["holes"].append(dict(bottom=[26,18],top=[20,15],diameter=2))
        with self.assertRaisesRegex(ValueError,"separation"):
            angled775.candidate(self.doc)

    def test_profile_and_target_rejections(self):
        self.doc["target"]["volume_mm3"]=self.blank
        with self.assertRaisesRegex(ValueError,"volume"):
            angled775.candidate(self.doc)
        self.spec["vertices"]=[[0,0],[80,48],[80,0],[0,48]]
        with self.assertRaisesRegex(ValueError,"self-intersecting"):
            angled775.candidate(self.doc)

    def test_invalid_bores(self):
        for d in (True,0,.01,float("nan"),float("inf"),"$missing"):
            self.hole["diameter"]=d
            with self.assertRaises(ValueError):
                angled775.candidate(self.doc)

    def test_unmarked_or_uncertain(self):
        self.spec["distance"]=12
        with self.assertRaisesRegex(ValueError,"marked"):
            angled775.candidate(self.doc)
        self.spec["distance"]="$thickness"
        self.doc["drawing"]["assumptions"]=["estimated thickness"]
        with self.assertRaisesRegex(ValueError,"assumed"):
            angled775.candidate(self.doc)

    def test_bad_measurements(self):
        for key, val in (("direction",[0,0,0]),("direction",[2,1,4.4]),("direction",[0,0,1]),
                         ("start_z",1),("end_z",13),("point",[23,17,6]),("diameter",6.02),
                         ("point",[float("nan"),0,0]),("point",[0,1])):
            bad = dict(self.evidence,holes=[dict(self.evidence["holes"][0],**{key:val})])
            self.assertFalse(angled775.verify(self.doc,bad)["verified"],key)
        for key in self.evidence:
            bad = dict(self.evidence)
            del bad[key]
            self.assertFalse(angled775.verify(self.doc,bad)["verified"],key)

    def test_measured_span_against_original(self):
        self.evidence["bounds_mm"]=[-.008,0,0,80.008,48,12]
        result=angled775.verify(self.doc,self.evidence)
        self.assertFalse(result["verified"])
        self.assertIn("bounds_mismatch",[row["code"] for row in result["issues"]])

    def test_flat_end_from_either_face(self):
        for entry in ("top","bottom"):
            with self.subTest(entry=entry):
                self.hole.update(entry=entry, depth=["div","$thickness",2])
                result = angled775.candidate(self.doc)
                args = result["submit_arguments"]
                csharp774.validate(args)
                cut = args["params"]["steps"][1]
                edge = 3*math.sqrt(45/189)
                dz = 6*12/math.sqrt(189)
                lo,hi = (12-dz-edge,12) if entry=="top" else (0,dz+edge)
                self.assertAlmostEqual(cut["origin"][2] if entry=="top" else
                                       cut["origin"][2]+cut["h"]*cut["dir"][2],
                                       12-dz if entry=="top" else dz)
                self.evidence["volume_mm3"] = self.blank-54*math.pi
                wall = self.evidence["holes"][0]
                wall.update(start_z=lo,end_z=hi)
                z = 12-dz if entry=="top" else dz
                point = [20+z/2,15+z/4,z]
                self.evidence["cut_faces"] = []
                self.assertFalse(angled775.verify(self.doc,self.evidence)["verified"])
                self.evidence["cut_faces"] = [dict(kind="plane",point=point,direction=[-2,-1,-4])]
                self.assertTrue(angled775.verify(self.doc,self.evidence)["verified"])
                wall.update(start_z=0,end_z=12)
                self.assertFalse(angled775.verify(self.doc,self.evidence)["verified"])

    def test_invalid_blind_bore(self):
        for fields in (dict(depth=4),dict(entry="bottom"),dict(entry="side",depth=6),
                       dict(entry="top",depth=.5),dict(entry="bottom",depth=13),
                       dict(entry="top",depth=True)):
            self.spec["holes"] = [dict(self.hole, **fields)]
            with self.assertRaises(ValueError):
                angled775.candidate(self.doc)

    def test_internal_crossing_and_split_walls(self):
        self.spec.update(allow_intersections=True, holes=[
            dict(bottom=[15,15],top=[27,15],diameter=4),
            dict(bottom=[27,15],top=[15,15],diameter=4)])
        result = angled775.candidate(self.doc)
        csharp774.validate(result["submit_arguments"])
        self.evidence.update(volume_mm3=self.blank-96*math.pi*math.sqrt(2)+128/3, holes=[
            dict(point=[21,15,6],direction=[1,0,1],diameter=4,start_z=0,end_z=6),
            dict(point=[21,15,6],direction=[-1,0,1],diameter=4,start_z=0,end_z=12),
            dict(point=[21,15,6],direction=[-1,0,-1],diameter=4,start_z=6,end_z=12)])
        self.assertTrue(angled775.verify(self.doc,self.evidence)["verified"])
        self.evidence["holes"][0]["end_z"] = .2
        self.assertFalse(angled775.verify(self.doc,self.evidence)["verified"])
        self.evidence["holes"][0]["end_z"] = 6
        self.evidence["holes"].pop()
        self.assertFalse(angled775.verify(self.doc,self.evidence)["verified"])

    def test_unequal_crossing(self):
        self.spec.update(allow_intersections=True, holes=[
            dict(bottom=[15,15],top=[27,15],diameter=4),
            dict(bottom=[27,15],top=[15,15],diameter=3)])
        result = angled775.candidate(self.doc)
        # Independent midpoint integration along the common normal.
        n = 100000
        correction = 8*1.5/n*math.fsum(math.sqrt((4-y*y)*(2.25-y*y))
                                       for y in ((i+.5)*1.5/n for i in range(n)))
        self.assertAlmostEqual(result["predicted"]["volume_mm3"],
                               self.blank-75*math.pi*math.sqrt(2)+correction,places=6)

    def test_reject_ambiguous_intersections(self):
        self.spec.update(allow_intersections=True, holes=[
            dict(bottom=[15,15],top=[27,15],diameter=4)])
        for bottom,top in (([15,15],[27,15]),([27,16],[15,16]),([17,15],[15,15])):
            self.spec["holes"][1:] = [dict(bottom=bottom,top=top,diameter=3)]
            with self.assertRaises(ValueError):
                angled775.candidate(self.doc)
        self.spec.update(allow_intersections=1,holes=[])
        with self.assertRaises(ValueError):
            angled775.candidate(self.doc)
