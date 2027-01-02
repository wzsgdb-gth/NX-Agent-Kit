# SPDX-License-Identifier: LicenseRef-NXAK-Personal-1.1
"""Synthetic survey evidence only. No NX session or private drawing required."""
import json
import math
import unittest
from copy import deepcopy

from radial_verify776 import verify


def row(kind="bore", index=2):
    result = dict(id="group", kind=kind, index=index, center=[0,0], normal=(1.,0.),
                  nominal=[10,0], point=(10,0), tolerance_mm=.01, z=[1,11])
    if kind == "bore":
        result["radius"] = 2.
    return result


def survey(faces, edges):
    return dict(units="mm", body_count=1, consistency_faults=0, edges=edges, faces=faces)


def bore(x=10., r=2.):
    f = dict(kind="Cylindrical",uf_type=16,axis=[0,0,-1],sign=-1,radius=r,
             point=[x,0,5],bounds=[x-r,-r,2,x+r,r,8],edges=[0,1])
    edges = [dict(kind="arc",length=2*math.pi*r,bounds=[x-r,-r,z,x+r,r,z],
                  ends=[[x-r,0,z],[x-r,0,z]]) for z in (2,8)]
    return survey([f],edges)


def plane(lo=-5, hi=5, edges=()):
    return dict(kind="Planar",uf_type=22,point=[10,(lo+hi)/2,5],axis=[-1,0,0],
                outward_normal=[1,0,0], bounds=[10,lo,2,10,hi,8],sign=-1,edges=list(edges))


def split():
    edges = [dict(kind="line",length=6,bounds=[10,y,2,10,y,8],
                  ends=[[10,y,2],[10,y,8]]) for y in (-2,2)]
    wall = dict(kind="Cylindrical",uf_type=16,axis=[0,0,1],sign=-1,radius=2,
                point=[10,0,5],bounds=[8,-2,2,10,2,8],edges=[0,1])
    return survey([plane(-6,-2,[0]),plane(2,7,[1]),wall],edges)


class RadialEvidence(unittest.TestCase):
    def test_bore_identity_and_positive_axial_intersection(self):
        target, m = row(), bore()
        result = verify([target],m)
        self.assertTrue(result["verified"])
        self.assertEqual(result["matches"][0]["overlap_mm"],6)
        json.dumps(result,allow_nan=False)
        for bad in (dict(target,z=[8,15]), dict(target,z=[0,1]),
                    dict(target,point=[10,.003]),dict(target,radius=1.9989)):
            self.assertFalse(verify([bad],m)["verified"])
        for bad in (dict(sign=1),dict(axis=[.6,0,.8]),dict(point=[10,1,2])):
            self.assertFalse(verify([target],dict(m,faces=[dict(m["faces"][0],**bad)]))["verified"])

    def test_diameter_provenance_is_step_and_field_specific(self):
        dim = dict(id="drill", estimated=False, value=4., refs=[[2,"d"]])
        for refs in ([], [dict(dim,refs=[[2,"h"],[3,"d"]])]):
            self.assertEqual(verify([row()],bore(),refs)["matches"][0]["diameter_source"], "plan_only")
        hit = verify([row()],bore(),[dim])["matches"][0]
        self.assertEqual((hit["diameter_source"],hit["dimension_id"],hit["declared_mm"]),
                         ("declared_dimension","drill",4.))
        for dims in ([dim,dim],[dict(dim,value=5)],[dict(dim,estimated=True)]):
            self.assertFalse(verify([row()],bore(),dims)["verified"])

    def test_separate_nominal_and_command_limits(self):
        target = dict(row(), point=[10.009,0])
        self.assertTrue(verify([target],bore(10.008))["verified"])
        self.assertFalse(verify([target],bore(10.0105))["verified"])
        self.assertFalse(verify([target],bore(10.006))["verified"])
        self.assertFalse(verify([row()],bore(r=2.0011))["verified"])

    def test_open_arc_and_forged_rims_fail(self):
        self.assertFalse(verify([row()],split())["verified"])
        for change in (dict(length=11.9),dict(kind="line"),dict(ends=[[8,0,2],[12,0,2]]),
                       dict(bounds=[8,-2,2,11,2,2])):
            m = bore()
            m["edges"][0].update(change)
            self.assertFalse(verify([row()],m)["verified"])
        m = bore()
        m["edges"].append(dict(kind="line"))
        m["faces"][0]["edges"].append(2)
        self.assertFalse(verify([row()],m)["verified"])

    def test_flat_side_direction_and_disconnected_same_plane(self):
        target = row("flat")
        for sign in (1,-1):
            self.assertTrue(verify([target],survey([dict(plane(),sign=sign)],[]))["verified"])
        for face in (plane(3,8),dict(plane(),axis=[0,1,0]),
                     dict(plane(),axis=[0,0,1]),dict(plane(),point=[-10,0,5],bounds=[-10,-5,2,-10,5,8])):
            self.assertFalse(verify([target],survey([face],[]))["verified"])
        self.assertFalse(verify([dict(target,point=[10.003,0])],survey([plane()],[]))["verified"])

    def test_flat_requires_measured_material_side_on_every_piece(self):
        for normal in (None, [-1,0,0], [1,0,1], [1,0.1,0], [True,0,0], [2,0,0]):
            for data in (survey([plane()],[]), split()):
                face = data["faces"][0]
                if normal is None:
                    del face["outward_normal"]
                else:
                    face["outward_normal"] = normal
                self.assertFalse(verify([row("flat")],data)["verified"])

    def test_interrupted_flat_requires_common_inner_wall_and_two_contacts(self):
        target, m = row("flat"), split()
        result = verify([target],m)
        self.assertTrue(result["verified"])
        self.assertEqual(result["matches"][0]["faces"],[0,1])
        for patch in (dict(edges=[1]),dict(sign=1),dict(radius=2.5),dict(bounds=[8,-2,8,10,2,9])):
            wrong = deepcopy(m)
            wrong["faces"][-1].update(patch)
            self.assertFalse(verify([target],wrong)["verified"])
        wrong = deepcopy(m)
        wrong["edges"][0]["ends"][0][1] -= 1
        self.assertFalse(verify([target],wrong)["verified"])

    def test_rotated_translated_flat(self):
        a = math.pi/5
        x,y = math.cos(a),math.sin(a)
        p = [4+10*x,6+10*y]
        target = dict(row("flat"),center=[4,6],point=p,nominal=p,normal=[x,y])
        face = dict(plane(),point=p+[5],axis=[x,y,0],outward_normal=[x,y,0],
                    bounds=[p[0]-5*y,p[1]-5*x,2,p[0]+5*y,p[1]+5*x,8])
        self.assertTrue(verify([target],survey([face],[]))["verified"])

    def test_ambiguous_or_reused_face_never_passes(self):
        m = bore()
        duplicate = dict(m,faces=m["faces"]*2)
        self.assertEqual(verify([row()],duplicate)["issues"][0]["code"],"ambiguous")
        self.assertEqual(verify([row(),row(index=3)],m)["issues"][0]["code"],"face_reused")
        self.assertFalse(verify([row(),row()],m)["verified"])
        self.assertFalse(verify([row("flat")],survey([plane(),plane()],[]))["verified"])

    def test_invalid_measurement_or_declaration_fails_closed(self):
        m = bore()
        for rows,bad in (([],m),([row()],dict(m,units="in")),([row()],dict(m,body_count=True)),
                         ([row()],dict(m,consistency_faults=1)),([row()],dict(m,edges=[])),
                         ([dict(row(),tolerance_mm=float("nan"))],m),([dict(row(),index=True)],m)):
            result = verify(rows,bad)
            self.assertFalse(result["verified"])
            self.assertTrue(result["issues"])
            json.dumps(result,allow_nan=False)
