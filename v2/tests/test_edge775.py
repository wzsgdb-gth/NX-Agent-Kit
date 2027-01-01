# SPDX-License-Identifier: LicenseRef-NXAK-Personal-1.1
import copy
import math
import unittest

import angled775
import csharp774
import edge775


class VerticalCorners(unittest.TestCase):
    def setUp(self):
        self.spec = dict(vertices=[[0,0],[80,0],[80,32],[56,48],[32,48],[32,36],[0,36]],
                         distance="$h",edges=[dict(op="fillet",vertices=[0,2,5],size=3),
                                              dict(op="chamfer",vertices=[1,3],size=2)])
        self.doc = dict(drawing=dict(title="Corner",units="mm",views=["Top"],assumptions=[],
                                     unresolved=[],dimensions=dict(h=dict(view="Top",mm=12,source="marked"))),
                        target=dict(size_mm=[80,48,12]),angled=self.spec)

    def test_mixed(self):
        result = angled775.candidate(self.doc)
        args = result["submit_arguments"]
        csharp774.validate(args)
        steps = args["params"]["steps"]
        self.assertEqual([s["op"] for s in steps],["extrude","fillet","fillet","chamfer"])
        self.assertEqual(steps[2]["edges"],[[32,36,0,32,36,12]])
        # The convex and reflex right blends cancel. Two independent
        # non-right terms remain, plus the 2 x 2 right chamfer.
        half = math.atan2(24,16)/2
        blank = 80*48-32*12-24*16/2
        area = blank - 9*(math.tan(half)-half)-2-2*16/math.hypot(24,16)
        self.assertAlmostEqual(result["predicted"]["volume_mm3"],12*area)
        self.assertEqual(len(result["outline"]),12)
        for e in result["outline"]:
            if e["kind"] == "arc":
                for p in (e["start"],e["end"]):
                    self.assertAlmostEqual(math.dist(p,e["center"]),3)

    def test_acute_bounds_and_winding(self):
        self.spec.update(vertices=[[0,0],[40,0],[20,40]],
                         edges=[dict(op="fillet",vertices=[2],size="$r")])
        self.doc["drawing"]["dimensions"]["r"] = dict(view="Top",mm=3,source="marked")
        self.doc["target"]["size_mm"] = [40,40-3*(math.sqrt(5)-1),12]
        for sign in (1,-1):
            result = angled775.candidate(self.doc)
            arc, = result["edge_checks"]
            self.assertAlmostEqual(arc["sweep_rad"],sign*2*math.atan(2))
            self.assertAlmostEqual(result["predicted"]["volume_mm3"],12*(800-9*(2-math.atan(2))))
            self.spec["vertices"][:2] = self.spec["vertices"][1::-1]
        self.spec["edges"][0]["op"] = "chamfer"
        self.doc["target"]["size_mm"][1] = 40-6/math.sqrt(5)
        self.assertAlmostEqual(angled775.candidate(self.doc)["predicted"]["volume_mm3"],12*(800-3.6))

    def test_verified_support_and_bores(self):
        self.spec["edges"] = [dict(op="fillet",vertices=[5],size=3),dict(op="chamfer",vertices=[1],size=2)]
        self.spec["holes"] = [dict(bottom=[10,10],top=[10,10],diameter=6)]
        result = angled775.candidate(self.doc)
        wall = dict(point=[29,39,6],direction=[0,0,-1],diameter=6,start_z=0,end_z=12)
        hole = dict(wall,point=[10,10,0])
        evidence = dict(result["predicted"],body_count=1,holes=[wall,hole],
                        edge_faces=[dict(wall,kind="cylinder",radius=3,sign=-1),
                                    dict(kind="plane",point=[78,0,0],direction=[-1,1,0])],
                        edges_mm=[[x,y,12,x,y,0] for x,y in ((29,36),(32,39),(78,0),(80,2))])
        self.assertEqual(edge775.bore_rows(result,evidence),[hole])
        self.assertTrue(angled775.verify(self.doc,evidence)["verified"])
        for mutate in (lambda e:e["edge_faces"][0].update(sign=1),
                       lambda e:e["edge_faces"][0].update(end_z=11),
                       lambda e:e["edge_faces"][1].update(direction=[1,1,0]),
                       lambda e:e["holes"].append(wall),
                       lambda e:e["holes"].pop(0),
                       lambda e:e["edges_mm"].pop()):
            bad = copy.deepcopy(evidence)
            mutate(bad)
            self.assertFalse(angled775.verify(self.doc,bad)["verified"])

    def test_guard(self):
        for indices,size in (([0,0],2),([True],2),([-1],1),([7],1),([],2),([0],0),
                             ([4,5],6),([4],13),([1],float("nan"))):
            self.spec["edges"] = [dict(op="fillet",vertices=indices,size=size)]
            with self.subTest(indices=indices,size=size), self.assertRaises(ValueError):
                angled775.candidate(self.doc)

    def test_clearance(self):
        self.spec["edges"] = [dict(op="fillet",vertices=[0],size=10)]
        for change in (dict(holes=[dict(bottom=[3,3],top=[4,4],diameter=2)]),
                       dict(cuts=[dict(op="sphere",center=[3,3,12],diameter=2)]),
                       dict(cuts=[dict(op="plane",point=[5,0,12],normal=[-1,0,1])])):
            with self.subTest(change=change), self.assertRaisesRegex(ValueError,"edge treatment"):
                angled775.candidate(dict(self.doc,angled=dict(self.spec,**change)))
        self.spec["cuts"] = [dict(op="sphere",center=[30,20,12],diameter=4)]
        self.assertEqual(angled775.candidate(self.doc)["submit_arguments"]["params"]["steps"][1]["op"],"sphere")


if __name__ == "__main__":
    unittest.main()
