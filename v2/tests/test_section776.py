# SPDX-License-Identifier: LicenseRef-NXAK-Personal-1.1
import math
import unittest
from unittest.mock import patch

import background
import background_shapes as shapes
import csharp774
import section776
import model_extensions773


def section(**extra):
    return dict(dict(axis="X", lo=-3, hi=1, vertices=[[0,0],[4,0],[4,2,5,1],[0,2]]), **extra)


steps = [dict(op="section_prism", **section()),
         dict(op="profile_hole", origin=[1,2,1], axis=[-1,0,0], diameter=1, depth=4, through=True),
         dict(op="symbolic_thread", origin=[1,2,1], axis=[-1,0,0], major=1.2, minor=1,
              pitch=.2, internal=True)]


def data(rows):
    return dict(shape="compound", params=dict(steps=rows, expected_mm3=32+math.pi))


class Sections(unittest.TestCase):
    def test_area(self):
        for axis in "XYZ":
            self.assertAlmostEqual(section776.volume(section(axis=axis)),32+2*math.pi)
        self.assertAlmostEqual(section776.volume(section(vertices=[[0,2],[4,2],[4,0,5,1],[0,0]])),
                               32+2*math.pi)
        self.assertAlmostEqual(section776.volume(section(vertices=[[1,0],[0,1,-1,0],[0,0]])),3*math.pi)

    def test_nonzero_winding_area_does_not_excuse_crossings(self):
        import program776
        p = dict(op="section_prism",axis="Z",lo=0,hi=1,vertices=[[0,0],[5,4],[0,4],[3,0]])
        with self.assertRaises(ValueError):
            shapes.recipe(dict(shape="compound",params=dict(steps=[p],expected_mm3=4)))
        with self.assertRaises(ValueError):
            program776.compile_plan("emit('section_prism',axis='Z',lo=0,hi=1,vertices=[[0,0],[5,4],[0,4],[3,0]])\nexpect(4)")

    def test_invalid(self):
        for changes in [dict(hi=-4),dict(axis="Q"),dict(vertices=None),dict(vertices=[[0,0],[0,2,0,1],[1,1]])]:
            with self.assertRaises(ValueError):
                section776.volume(section(**changes))
        for rows in [steps[::-1],steps+[dict(steps[-1],path="file")],steps*50,
                     steps+[dict(op="prism", mode="subtract", origin=[0,0,0],u=[1,0,0],
                                normal=[0,0,1],vertices=[[0,0],[5,0],[0,5]],distance=1)]]:
            with self.assertRaises(ValueError):
                shapes.recipe(data(rows))

    def test_route(self):
        req = data(steps)
        self.assertTrue(background._extended(shapes.recipe(req)[0]))
        with self.assertRaises(ValueError):
            csharp774.validate(req)
        self.assertFalse(model_extensions773.nxak_check_model(**req)["csharp_recipe_supported"])

    def test_parameters(self):
        import parametric70
        draft = dict(op="face_draft", origin=[0,0,0], axis=[0,0,1], angle="$a",
                     faces=[dict(point=[0, "$mid", 10], normal=[-1,0,0])])
        p = dict(variables={"a":5,"mid":15},
                 steps=[dict(op="box",l=40,w=30,h=20),draft],
                 expected_mm3=["sub",24000,["mul",6000,["tan_deg","$a"]]])
        plan,_,volume = shapes.recipe(dict(shape="parametric",params=p))
        self.assertAlmostEqual(volume,24000-6000*math.tan(math.radians(5)))
        self.assertTrue(background._extended(plan))
        self.assertEqual(parametric70.expand(dict(p,steps=steps))["steps"],steps)
        for bad in [["tan_deg",90],["sqrt",-1],["sin_deg",1,2],["cos_deg",99999]]:
            with self.assertRaises(ValueError):
                parametric70.expand(dict(p,expected_mm3=bad))

    def test_reopen(self):
        req = data(steps)
        plan, _, volume = shapes.recipe(req)
        proof = dict(verified=[2,3],sha256="abc",request_digest=shapes.digest(req),volume_mm3=volume)
        with patch.object(shapes, "read_json",return_value=proof):
            self.assertTrue(background._reopened(background.Path("."),plan,req,"abc",volume)["reopened"])
        for changes in [dict(verified=[2]),dict(request_digest=""),dict(sha256="wrong"),dict(volume_mm3=volume+.01)]:
            with patch.object(shapes, "read_json",return_value=dict(proof,**changes)), self.assertRaises(ValueError):
                background._reopened(background.Path("."),plan,req,"abc",volume)

    def test_helical_readback(self):
        spec = dict(op="detailed_thread", origin=[0,0,0], axis=[0,0,1],
                    internal=False, length=12, major=24, minor=22.16, pitch=1.5)
        req = data([dict(op="cylinder", d=24, h=15), spec])
        plan, _, volume = shapes.recipe(req)
        proof = dict(verified=[2], sha256="abc", request_digest=shapes.digest(req),
                     volume_mm3=volume, thread=dict(backend="ThroughCurves+Subtract",
                     measured_pitch_mm=1.5, quarter_turn_mm=.375, roots_checked=4))
        with patch.object(shapes, "read_json", return_value=proof):
            self.assertTrue(background._reopened(background.Path("."),plan,req,"abc",volume)["helical_cut"]["approximate"])
            proof["thread"]["quarter_turn_mm"] = -.375
            with self.assertRaises(ValueError):
                background._reopened(background.Path("."),plan,req,"abc",volume)
        with self.assertRaises(ValueError):
            shapes.recipe(data(req["params"]["steps"]+[steps[1]]))
