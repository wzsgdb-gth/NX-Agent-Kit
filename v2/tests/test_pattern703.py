"""Plate recipe, measured axis layout and motion after edits."""
import ast
import math
from pathlib import Path
from types import SimpleNamespace as NS
from unittest import TestCase
from unittest.mock import Mock

import pattern703 as plate

BASE = dict(length=120, width=64, height=10, pitch=40, margin=12, d=8)
CHANGED = dict(length=140, width=72, height=12, pitch=44, margin=14, d=10)


class Pattern(TestCase):
    def test_metrics(self):
        ast.parse(Path(plate.__file__).read_bytes(), feature_version=(3, 7))
        for p, volume in ((BASE, 76800 - math.pi * 960),
                          (CHANGED, 120960 - math.pi * 1800)):
            job, cuts, target = plate.compile_plan(p)
            self.assertEqual(job, dict(op="native_pattern", params=p))
            self.assertIsNot(job["params"], p)
            self.assertEqual(cuts, [])
            self.assertAlmostEqual(target, volume)

    def test_limits(self):
        for change in (dict(pitch=56), dict(pitch=8), dict(margin=4), dict(margin=28),
                       dict(d=0), dict(d=True), dict(d="8+1"), dict(height=math.inf),
                       dict(width=math.nan), dict(length=100001), dict(count=3)):
            with self.subTest(change=change), self.assertRaises(ValueError):
                plate.compile_plan(dict(BASE, **change))

    def test_symmetric_formulas(self):
        values = dict(BASE, left=20, mid=60, right=100, back=52)
        self.assertEqual(dict(BASE, **plate._derived(BASE)), values)
        self.assertEqual(plate._derived(CHANGED), dict(left=26, mid=70, right=114, back=58))
        rows = {"nxak_" + key: dict(mm=v) for key, v in values.items()}
        rows["nxak_left"]["formula"] = "nxak_mid - nxak_pitch"
        rows["nxak_mid"]["formula"] = "nxak_length/2"
        rows["nxak_right"]["formula"] = "nxak_mid+nxak_pitch"
        rows["nxak_back"]["formula"] = "nxak_width-nxak_margin"
        self.assertEqual(plate.checked_expressions("native_pattern", BASE, rows), rows)
        for invalid in (dict(mm=52, formula="52"), dict(mm=52), dict(mm=True),
                        dict(mm=52, formula="nxak_width-nxak_pitch")):
            with self.assertRaises(ValueError):
                plate.checked_expressions("native_pattern", BASE, dict(rows, nxak_back=invalid))

    def test_hole_locations_after_edit(self):
        nx = Mock()
        uf = Mock()
        body = Mock()
        coords = [(x, y) for y in (58., 14.) for x in (114., 26., 70.)]
        body.GetFaces.return_value = [NS(Tag=i, SolidFaceType=nx.Face.FaceType.Cylindrical)
                                      for i in range(len(coords))]
        uf.Modeling.AskFaceData.side_effect = lambda i: (16, (*coords[i], 0.), (0, 0, 1),
                                                        (), 5., 0., -1)
        uf.ModlGeneral.AskBoundingBox.return_value = [0, 0, 0, 0, 0, 12]
        plate._check_holes(nx, uf, body, CHANGED)
        for bad in ((100, 52), coords[1], (114, 58.5)):
            coords[0] = bad
            with self.assertRaises(RuntimeError):
                plate._check_holes(nx, uf, body, CHANGED)
        coords[0] = (114, 58)
        uf.ModlGeneral.AskBoundingBox.return_value[5] = 10
        with self.assertRaises(RuntimeError):
            plate._check_holes(nx, uf, body, CHANGED)
