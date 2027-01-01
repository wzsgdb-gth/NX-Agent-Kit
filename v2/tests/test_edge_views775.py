# SPDX-License-Identifier: LicenseRef-NXAK-Personal-1.1
import math
import struct
import unittest
import zlib

import angled775
import drawing_review775 as review
import views775


def image():
    # Independent outlines at two pixels per mm.
    def chunk(name,data):
        return struct.pack(">I",len(data))+name+data+struct.pack(">I",zlib.crc32(name+data))
    raw = bytearray()
    for y in range(144):
        raw.append(0)
        for x in range(280):
            a,b = (x-6)/2,(102-y)/2
            top = (0 <= a <= 80 and 0 <= b <= 48 and a-b <= 76 and
                   (a >= 18 or b >= 18 or (18-a)**2+(18-b)**2 <= 324))
            front = 6 <= x <= 166 and 112 <= y <= 136
            right = 176 <= x <= 272 and 112 <= y <= 136
            raw.append(0 if top or front or right else 255)
    filled = raw[:]
    for i in range(281,len(raw)-281):
        if i%281 and not any(filled[i+d] for d in (-281,-1,1,281)):
            raw[i] = 255
    return (bytes.fromhex("89504e470d0a1a0a")+
            chunk(b"IHDR",struct.pack(">IIBBBBB",280,144,8,0,0,0,0))+
            chunk(b"IDAT",zlib.compress(raw))+chunk(b"IEND",b""))


class EdgeViews(unittest.TestCase):
    def setUp(self):
        self.model = dict(drawing=dict(title="Bracket",units="mm",views=["Top"],assumptions=[],
                                   unresolved=[],dimensions=dict(h=dict(mm=12,source="marked",view="Top"))),
                          target=dict(size_mm=[80,48,12]),
                          angled=dict(vertices=[[0,0],[80,0],[80,48],[0,48]],distance="$h",
                                      edges=[dict(op="fillet",vertices=[0],size=18),
                                             dict(op="chamfer",vertices=[1],size=4)]))
        self.plan = angled775.candidate(self.model)
        self.points = [[18,0],[76,0],[80,4],[80,48],[0,48],[0,18]]
        edges = [a+[z]+b+[z] for a,b in zip(self.points,self.points[1:]) for z in [0,12]]
        edges.extend(p+[12]+p+[0] for p in self.points)
        self.evidence = dict(self.plan["predicted"],body_count=1,holes=[],edges_mm=edges,
                             vertices_mm=[p+[z] for p in self.points for z in (0,12)],
                             edge_faces=[dict(kind="cylinder",point=[18,18,10],direction=[0,0,-1],
                                              sign=1,radius=18,start_z=0,end_z=12),
                                         dict(kind="plane",point=[78,2,3],direction=[1,-1,0])])
        self.crops = dict(top=[0,0,170,108],front=[0,108,169,144],right=[169,108,280,144])

    def test_endpoints_and_segments(self):
        ref = views775._project(self.evidence,{k:dict(segments_mm=[]) for k in self.crops})
        self.assertEqual(len(ref["top"]["segments_mm"]),5)
        doc = dict(self.model,reference_views=ref)
        self.assertTrue(review.projected_check(doc,self.plan)["verified"])
        self.assertTrue(review.check(doc,self.model,[],self.evidence)["verified"])
        self.evidence["edges_mm"].append([0,18,0,18,0,0])
        self.assertFalse(review.check(doc,self.model,[],self.evidence)["verified"])

    def test_measurements(self):
        self.evidence["edge_faces"][0]["point"][0] += .003
        self.evidence["arcs_mm"] = ["ignore"]
        arc, = review.measured_geometry(self.model,self.evidence)["arcs_mm"]
        self.assertEqual(arc["center"],[18.003,18])
        self.assertNotEqual(arc["sweep_rad"],math.pi/2)
        self.evidence["edge_faces"].pop(0)
        self.assertFalse(review.outlines(b"",self.crops,self.evidence,model=self.model)["verified"])

    def test_png_without_references(self):
        png = image()
        predicted = review.projected_geometry(self.plan)
        for data,model in ((predicted,None),(self.evidence,self.model)):
            result = review.outlines(png,self.crops,data,model=model)
            self.assertTrue(result["verified"],result)
        predicted["arcs_mm"] = []
        predicted["edges_mm"].append([0,18,0,18,0,0])
        self.assertFalse(review.outlines(png,self.crops,predicted)["verified"])


    def test_arc_extremum_in_side_projection(self):
        self.model["angled"].update(vertices=[[0,0],[40,0],[20,40]],
                                    edges=[dict(op="fillet",vertices=[2],size=3)])
        ymax = 43-3*math.sqrt(5)
        self.model["target"]["size_mm"] = [40,ymax,12]
        data = review.projected_geometry(angled775.candidate(self.model))
        projected = views775._project(data,{k:dict(segments_mm=[]) for k in self.crops})
        lines = projected["right"]["segments_mm"]
        self.assertLess(max(x for l in lines for x in l[::2]),ymax)
        review._arc_segments(projected,data["arcs_mm"],data["bounds_mm"])
        self.assertAlmostEqual(max(x for l in lines for x in l[::2]),ymax)


if __name__ == "__main__":
    unittest.main()
