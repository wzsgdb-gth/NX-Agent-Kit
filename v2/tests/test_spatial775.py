# SPDX-License-Identifier: LicenseRef-NXAK-Personal-1.1
import copy
import json
from pathlib import Path
import unittest

import background_shapes as shapes
import csharp774
import drawing_review775 as dr


class Spatial(unittest.TestCase):
    def setUp(self):
        self.examples = json.loads((Path(__file__).resolve().parents[1]/"examples"/"spatial775.json").read_text("utf8"))

    def test_rotated_cut(self):
        data = self.examples[0]
        plan = shapes.recipe(data)[0]["steps"]
        self.assertEqual(plan[1]["points"][2], [16,-1,14])
        self.assertAlmostEqual(plan[1]["volume"],1728)
        self.assertAlmostEqual(plan[2]["volume"], 891*3.141592653589793)
        self.assertIn("12",csharp774._prepare(data)[1])
        step = data["params"]["steps"][1]
        step.update(normal=[1,1,1],u=[1,-1,0])
        self.assertAlmostEqual(shapes.recipe(data)[0]["steps"][1]["volume"],1728)

    def test_bad_frame(self):
        for bad in ({"u":[0,1,1]},{"normal":[0,0,0]},{"origin":[99999,0,0]},
                    {"vertices":[[0,0],[3,3],[0,3],[3,0]]},{"mode":"run"}):
            data = copy.deepcopy(self.examples[0])
            data["params"]["steps"][1].update(bad)
            with self.assertRaises(ValueError):
                csharp774.validate(data)

    def test_roof(self):
        data = self.examples[1]
        self.assertEqual(csharp774._prepare(data)[1][:3],("1","11","0"))
        data["params"]["expected_mm3"] += 10
        with self.assertRaises(ValueError):
            shapes.recipe(data)

    def test_measured_rounds(self):
        import angled775
        d = self.examples[2]
        candidate = angled775.candidate(d)
        self.assertEqual(len(candidate["edge_checks"]),5)
        self.assertTrue(dr.projected_geometry(candidate)["arcs_mm"])
        csharp774.validate(candidate["submit_arguments"])
