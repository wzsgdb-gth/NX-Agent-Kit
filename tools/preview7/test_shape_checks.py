"""Synthetic measurements for the C/F defaults. No NX process or SDK."""
import math
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from shape_checks import verify


def fixture(shape):
    if shape == "block":
        bounds, planes, edges = [0, 0, 0, 40, 30, 20], 6, 12
        volume, area, walls = 40*30*20, 2*(40*30 + 40*20 + 30*20), []
    elif shape == "shaft":
        bounds, planes, edges = [0, -10, -10, 30, 10, 10], 3, 4
        volume = math.pi * (10**2*10 + 6**2*20)
        area = math.tau * (10*10 + 6*20 + 10**2)
        walls = [dict(axis=[-1, 0, 0], point=[18, 0, 0], radius=6,
                      bounds=[10, -6, -6, 30, 6, 6], orientation=1),
                 dict(axis=[1, 0, 0], point=[0, 0, 0], radius=10,
                      bounds=[0, -10, -10, 10, 10, 10], orientation=1)]
    else:
        bounds, planes, edges = [-40, -40, 0, 40, 40, 10], 2, 12
        cap = math.pi * (40**2 - 15**2 - 4*4**2)
        volume, area = cap*10, cap*2 + math.tau * (40+15+4*4)*10
        walls = [dict(axis=[0, 0, -1], point=[x, y, 8], radius=r,
                      bounds=[x-r, y-r, 0, x+r, y+r, 10], orientation=1 if r == 40 else -1)
                 for x, y, r in [(0, 30, 4), (-30, 0, 4), (0, 0, 40),
                                 (0, -30, 4), (30, 0, 4), (0, 0, 15)]]
    body = dict(tag="4", name="", solid=True, faces=planes+len(walls), edges=edges,
                volume_mm3=round(volume, 3), area_mm2=round(area, 3), mass_kg=0)
    return dict(bounds=bounds, cylinders=walls, planes=planes), body


class ShapeChecks(unittest.TestCase):
    def test_defaults_and_box_padding(self):
        for shape in ("block", "shaft", "flange"):
            geometry, body = fixture(shape)
            self.assertIsNone(verify(shape, geometry, body))
            for row in [geometry] + geometry["cylinders"]:
                row["bounds"][0] -= 0.005
                row["bounds"][5] += 0.005
            self.assertIsNone(verify(shape, geometry, body))

    def test_body_and_topology(self):
        for shape in ("block", "shaft", "flange"):
            geometry, body = fixture(shape)
            for key in ("volume_mm3", "area_mm2", "faces", "edges", "solid"):
                with self.subTest(shape=shape, key=key), self.assertRaises(ValueError):
                    verify(shape, geometry, dict(body, **{key: body[key]+1}))
            with self.assertRaises(ValueError):
                verify(shape, dict(geometry, planes=0), body)
            geometry["bounds"][0] += 1
            geometry["bounds"][3] += 1
            with self.assertRaises(ValueError):
                verify(shape, geometry, body)

    def test_cylinder_measurements(self):
        for shape in ("shaft", "flange"):
            for change in (dict(axis=[0, 1, 0]), dict(point=[1, 1, 1]),
                           dict(radius=4.001), dict(orientation=0), dict(radius=math.inf),
                           dict(axis=[0, 0, math.nan]), dict(bounds=[0]*6)):
                geometry, body = fixture(shape)
                geometry["cylinders"][0].update(change)
                with self.subTest(shape=shape, change=change), self.assertRaises(ValueError):
                    verify(shape, geometry, body)

    def test_step_location(self):
        geometry, body = fixture("shaft")
        geometry["cylinders"][0]["bounds"][0] = 11
        with self.assertRaises(ValueError):
            verify("shaft", geometry, body)

    def test_pitch_rotation_and_duplicate(self):
        for point in ([0, 30.0006, 0], [18, 24, 10], [0.0009, 30.0005, 5]):
            geometry, body = fixture("flange")
            geometry["cylinders"][0]["point"] = point
            with self.assertRaises(ValueError):
                verify("flange", geometry, body)
        geometry, body = fixture("flange")
        geometry["cylinders"][0] = geometry["cylinders"][1].copy()
        with self.assertRaises(ValueError):
            verify("flange", geometry, body)

    def test_malformed(self):
        geometry, body = fixture("block")
        for args in (("other", geometry, body), ("block", {}, body),
                     ("block", geometry, None), ("block", dict(geometry, bounds=[False]*6), body),
                     ("block", geometry, dict(body, volume_mm3=10**500))):
            with self.assertRaises(ValueError):
                verify(*args)


if __name__ == "__main__":
    unittest.main()
