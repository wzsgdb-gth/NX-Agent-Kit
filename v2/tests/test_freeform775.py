# SPDX-License-Identifier: LicenseRef-NXAK-Personal-1.1
import math
import unittest

import freeform775 as ff


class FreeformStock(unittest.TestCase):
    def setUp(self):
        self.net = [[11,12,13,14],[10,22,15,17],[10,10,15,12],[10,13,15,18]]

    def test_layout_and_volume(self):
        v = ff.validate(80, 50, self.net)
        self.assertEqual(v, [80,50,11,12,13,14,10,22,15,17,10,10,15,12,10,13,15,18])
        self.assertEqual(ff.volume(v), 54250)
        # Tensor two-point Gauss quadrature independently integrates cubics.
        def basis(t):
            return [(1-t)**3, 3*t*(1-t)**2, 3*t*t*(1-t), t**3]

        nodes = [(1+s/math.sqrt(3))/2 for s in (-1, 1)]
        integral = sum(self.net[j][i]*basis(x)[i]*basis(y)[j]
                       for x in nodes for y in nodes
                       for i in range(4) for j in range(4))/4
        self.assertAlmostEqual(ff.volume(v), 80*50*integral)

    def test_all_poles_contribute(self):
        for k in range(16):
            net = [[10]*4 for _ in range(4)]
            net[k//4][k%4] = 18
            self.assertEqual(ff.volume(ff.validate(7, 6, net)), 441)

    def test_saddle_and_dimension_reference(self):
        net = [[10+i*j for i in range(4)] for j in range(4)]
        net[-1][-1] = "$h"
        v = ff.validate("$l", 10, net, lambda x: {"$h":19,"$l":20}.get(x,x))
        self.assertEqual(ff.volume(v), 2450)

    def test_invalid(self):
        for bad in (0, -1, 0.09, 100001, 10**1000, math.nan, math.inf, True, None, "1"):
            with self.assertRaises(ValueError):
                ff.validate(bad, 20, self.net)
            net = [row[:] for row in self.net]
            net[2][1] = bad
            with self.assertRaises(ValueError):
                ff.validate(10, 20, net)
        for bad in (None, self.net[:3], self.net + [[10]*4], [self.net[0][:3]]*4,
                    [[10]*4]*4, [[10+2*i+j for i in range(4)] for j in range(4)]):
            with self.assertRaises(ValueError):
                ff.validate(10, 20, bad)
        with self.assertRaises(ValueError):
            ff.volume([10]*17)

    def survey(self, swap=False, flip_x=False, flip_y=False):
        # Interior peak at (1/2, 1/2), z = 10+64*u*(1-u)*v*(1-v).
        net = [[10+64/9 if i in (1,2) and j in (1,2) else 10
                for i in range(4)] for j in range(4)]
        values = ff.validate(80, 50, net)
        grid = []
        for k in range(25):
            i,j = divmod(k,5)
            if swap:
                i,j = j,i
            u,v = (4-i if flip_x else i)/4, (4-j if flip_y else j)/4
            grid.append([80*u,50*v,10+64*u*(1-u)*v*(1-v)])
        face = dict(kind="Parametric",uf_type=43,grid=grid)
        bottom = dict(face,grid=[[x,y,0] for x,y,_ in grid])
        return values, dict(units="mm", body_count=1, consistency_faults=0,
                            bounds_mm=[0,0,0,80,50,14], volume_mm3=4000*(10+64/36),
                            faces=[bottom,face]+[dict(kind="Parametric",uf_type=43,
                                                      grid=[[0,0,0]]*25)]*4)

    def test_grid_orientations_and_peak(self):
        for i in range(8):
            v,s = self.survey(i&1,i&2,i&4)
            self.assertTrue(ff.verify(v,s))
            result = ff.comparison(v,s)
            self.assertEqual(result["expected_size_mm"],[80,50,14])
            self.assertLess(result["max_grid_error_mm"],1e-10)

    def test_every_point_required(self):
        for k in range(25):
            v,s = self.survey()
            grid = s["faces"][1]["grid"]
            grid[k][2] += .01
            self.assertFalse(ff.verify(v,s))
            grid[k] = grid[(k+1)%25]
            self.assertFalse(ff.verify(v,s))

    def test_bad_evidence(self):
        v,s = self.survey()
        for key,value in (("volume_mm3",40000),("volume_mm3",math.nan),("units","in"),
                          ("consistency_faults",1),("body_count",True),("faces",[]),
                          ("bounds_mm",[1,0,0,81,50,14]),("bounds_mm",[0,0,0,80,50,15])):
            self.assertFalse(ff.verify(v,dict(s,**{key:value})))
        for key,value in (("kind","Planar"),("uf_type",22),("grid",[[0,0,10]]*25),
                          ("grid",[[math.inf,0,10]]*25),("grid",[])):
            v,s = self.survey()
            s["faces"][1][key] = value
            self.assertFalse(ff.verify(v,s))
        self.assertFalse(ff.verify(None,None))

    def test_asymmetric_saddle_uses_measured_xy(self):
        values = ff.validate(80, 50, [[10+i*j for i in range(4)] for j in range(4)])
        _, s = self.survey(True, True, False)
        s.update(bounds_mm=[0,0,0,80,50,19], volume_mm3=49000)
        grid = s["faces"][1]["grid"]
        for p in grid:
            p[2] = 10+9*p[0]*p[1]/4000
        self.assertTrue(ff.verify(values,s))
        grid[5],grid[6] = grid[6],grid[5]
        self.assertFalse(ff.verify(values,s))

    def test_off_center_peak(self):
        # z = 20 - (3u-1)^2 - (3v-2)^2; neither peak coordinate is on the grid.
        x, y = [-1,1,0,-4], [-4,0,1,-1]
        v = ff.validate(80, 50, [[20+a+b for a in x] for b in y])
        self.assertAlmostEqual(ff.comparison(v,None)["expected_size_mm"][2],20,delta=.0001)
