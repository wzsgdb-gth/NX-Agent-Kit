# SPDX-License-Identifier: LicenseRef-NXAK-Personal-1.1
import math
import unittest

import angled775
import csharp774
import surface775


class SurfaceCuts(unittest.TestCase):
    def setUp(self):
        self.plane = dict(op="plane",point=[60,20,12],normal=[1,1,4])
        self.cap = dict(op="sphere",center=[40,12,14],diameter=10)
        self.spec = dict(vertices=[[0,0],[80,0],[80,40],[0,40]],distance="$t",
                         cuts=[self.plane,self.cap])
        self.doc = dict(drawing=dict(title="Stock",units="mm",views=["Top"],
                                    dimensions=dict(t=dict(view="Top",mm=12,source="marked")),
                                    assumptions=[],unresolved=[]),
                        target=dict(size_mm=[80,40,12]),angled=self.spec)

    def candidate(self):
        result = angled775.candidate(self.doc)
        args = result["submit_arguments"]
        csharp774.validate(args)
        return args["params"]["steps"][1:],result["predicted"]["volume_mm3"]

    def test_rotated_cutter_and_cap(self):
        self.spec["holes"] = [dict(bottom=[12,12],top=[16,14],diameter=6)]
        (_,cutter,cap),volume = self.candidate()
        self.assertAlmostEqual(volume,38400-8000/3-36*math.pi-9*math.pi*math.sqrt(164))
        self.assertEqual(cap,dict(op="sphere",mode="subtract",center=[40,12,14],d=10))
        self.assertEqual(cutter["op"],"cylinder")
        self.assertEqual(cutter["mode"],"subtract")
        for xy in self.spec["vertices"]:
            for z in [0,12]:
                q = [a-b for a,b in zip(xy+[z],cutter["origin"])]
                height = sum(x*y for x,y in zip(q,cutter["dir"]))
                self.assertAlmostEqual(height,(sum(xy)+4*z-128)/math.sqrt(18))
                self.assertLess(height,cutter["h"])
                self.assertLess(sum(x*x for x in q)-height**2,(cutter["d"]/2)**2)

    def test_separate_wedges_concave_stock_both_windings(self):
        self.spec["vertices"] = [[0,0],[80,0],[80,40],[50,40],[50,10],[30,10],[30,40],[0,40]]
        self.spec["cuts"] = [dict(op="plane",point=[0,20,"$t"],normal=[0,1,2])]
        for _ in range(2):
            self.assertAlmostEqual(self.candidate()[1],2600*12-60*20*5)
            self.spec["vertices"].reverse()

    def test_multiple_caps(self):
        self.spec["cuts"] = [self.cap,dict(op="sphere",center=[60,20,"$t"],diameter=6)]
        self.assertAlmostEqual(self.candidate()[1],38400-54*math.pi)

    def test_plane_rejections(self):
        for normal in ([0,0,1],[0,0,0],[1,0,0],[1,1,-1],[1,1,1],[1,True,4]):
            self.spec["cuts"] = [dict(self.plane,normal=normal)]
            with self.assertRaises(ValueError):
                self.candidate()
        for p in ([80,40,12],[0,0,12],[0,0],["$unknown",20,12]):
            self.spec["cuts"] = [dict(self.plane,point=p)]
            with self.assertRaises(ValueError):
                self.candidate()

    def test_cap_and_pair_rejections(self):
        for center in ([0,10,12],[30,20,11],[40,15,17],[65,20,12]):
            cap = dict(self.cap,center=center)
            for cuts in ([self.plane,cap],[cap,self.plane]):
                self.spec["cuts"] = cuts
                with self.assertRaises(ValueError):
                    self.candidate()
        for cuts in (None,{},[1],[self.cap]*32,[self.cap]*2,[self.plane]*2,
                     [dict(self.cap,diameter=28)],[dict(self.cap,diameter=float("nan"))],
                     [dict(self.cap,script="no")],[dict(op="freeform")]):
            self.spec["cuts"] = cuts
            with self.assertRaises(ValueError):
                self.candidate()

    def test_bore_clearance(self):
        for a,b in (([32,12],[48,12]),([60,10],[70,20]),([40,12],[40,12])):
            self.spec["holes"] = [dict(bottom=a,top=b,diameter=4)]
            with self.assertRaisesRegex(ValueError,"clear"):
                self.candidate()

    def test_reopened_face_checks(self):
        rows,_ = self.candidate()
        plane = dict(kind="plane",point=[80,40,2],direction=[-2,-2,-8])
        cap = dict(kind="sphere",point=[40,12,14],radius=5)
        self.assertTrue(surface775.verify_cuts(rows,[cap,plane]))
        for faces in (None,[],[plane],[cap],[plane,dict(cap,radius=5.1)],
                      [plane,dict(cap,point=[41,12,14])],[cap,dict(plane,point=[80,40,2.1])],
                      [cap,dict(plane,direction=[1,1,5])],[cap,dict(plane,direction=[0,0,0])],
                      [cap,dict(plane,direction=[float("nan"),1,4])]):
            self.assertFalse(surface775.verify_cuts(rows,faces))

    def test_coplanar_floors_require_distinct_faces(self):
        first = dict(op="cylinder",origin=[10,10,4],dir=[0,0,1],d=3)
        second = dict(first,origin=[20,20,4])
        face = dict(kind="plane",point=[10,10,4],direction=[0,0,1])
        self.assertFalse(surface775.verify_cuts([first,second],[face]))
        self.assertTrue(surface775.verify_cuts([first,second],[face,dict(face,point=[20,20,4])]))

    def test_double_sphere(self):
        pair = dict(op="double_sphere",centers=[[24,16,"$t"],[30,16,12]],diameter=10)
        self.spec["cuts"] = [pair]
        rows, volume = self.candidate()
        self.assertAlmostEqual(volume,38400-448*math.pi/3)
        self.assertEqual(rows,[dict(op="sphere",mode="subtract",center=[x,16,12],d=10)
                               for x in [24,30]])
        faces = [dict(kind="sphere",point=row["center"],radius=5) for row in rows]
        self.assertTrue(surface775.verify_cuts(rows,faces[::-1]))
        self.assertFalse(surface775.verify_cuts(rows,[faces[0]]*2))
        pair["centers"][1] = [27,20,12]
        self.spec["cuts"] = [pair,self.plane,self.cap]
        rows, volume = self.candidate()
        self.assertEqual([r["op"] for r in rows],["sphere","sphere","cylinder","sphere"])
        # Distance = radius. The overlap of the hemispheres is 5*pi*r^3/24.
        self.assertAlmostEqual(volume,38400-8000/3-(36+9*125/8)*math.pi)

    def test_double_sphere_limits(self):
        pair = dict(op="double_sphere",centers=[[24,16,12],[30,16,12]],diameter=10)
        for centers in (None,[],[[20,20]],[[24,16,12],[30,16]],[[24,16,13],[30,16,13]],
                        [[24,16,12],[24,16,12]],[[24,16,12],[34,16,12]],
                        [[24,16,12],[35,16,12]],[[8,16,12],[4,16,12]]):
            self.spec["cuts"] = [dict(pair,centers=centers)]
            with self.assertRaises(ValueError):
                self.candidate()
        extra = dict(op="sphere",center=[38,16,12],diameter=10)
        singles = [dict(extra,center=p) for p in pair["centers"]]
        for cuts in ([pair,extra],[extra,pair],singles,[pair,pair],
                     [dict(pair,diameter=24)],[dict(pair,radii=[4,6])]):
            self.spec["cuts"] = cuts
            with self.assertRaises(ValueError):
                self.candidate()
        self.spec["cuts"] = [pair]
        self.spec["holes"] = [dict(bottom=[34,16],top=[34,16],diameter=2)]
        with self.assertRaisesRegex(ValueError,"clear"):
            self.candidate()

    def test_double_sphere_step_budget(self):
        self.spec["cuts"] = [dict(op="double_sphere",centers=[[x,10,12],[x+1,10,12]],diameter=2)
                             for x in range(3,67,4)]
        with self.assertRaisesRegex(ValueError,"31"):
            self.candidate()
