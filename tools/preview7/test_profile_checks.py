"""Analytical fixtures, independent of the NX builder and profile checker."""
from copy import deepcopy
import math
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from profile_checks import verify


SHAPES = ("plate", "extrude", "revolve", "arc_extrude")


def plane(normal, point):
    return dict(axis=[n / math.hypot(*normal) for n in normal], point=point)


def fixture(shape):
    walls = []
    if shape == "revolve":
        bounds = [0, -20, -20, 30, 20, 20]
        planes = [plane([-1, 0, 0], [x, 12, 0]) for x in (0, 30)]
        for r in (10, 20):
            walls.append(dict(axis=[-1, 0, 0], point=[15, 0, 0], radius=r,
                              bounds=[0, -r, -r, 30, r, r], orientation=1 if r == 20 else -1))
        section = math.pi*(20**2-10**2)
        area, volume, edges = 2*section + 30*math.tau*(10+20), section*30, 4
    else:
        if shape == "plate":
            vertices, h = [(0, 0), (100, 0), (100, 60), (0, 60)], 20
            holes = [(x, y, 4) for x in (88, 12) for y in (12, 48)]
            section, perimeter, edges = 6000, 320, 20
        elif shape == "extrude":
            vertices, h = [(0, 0), (80, 0), (60, 40), (20, 40)], 15
            holes = [(40, 20, 5)]
            section, perimeter, edges = (80+40)*40/2, 120+2*math.hypot(20, 40), 14
        else:
            vertices, h, holes = [(0, 30), (0, 0), (30, 0)], 12, []
            section, perimeter, edges = math.pi*30**2/4, 60+math.tau*30/4, 9
        bounds = [0, 0, 0, max(x for x, y in vertices), max(y for x, y in vertices), h]
        planes = [plane([0, 0, 1], [0, 0, z]) for z in (h, 0)]
        if shape == "arc_extrude":
            walls.append(dict(axis=[0, 0, -1], point=[0, 0, 6], radius=30,
                              bounds=bounds.copy(), orientation=1))
        else:
            vertices.append(vertices[0])
        for (x, y), (u, v) in zip(vertices, vertices[1:]):
            planes.append(plane([v-y, x-u, 0], [x, y, h]))
        for x, y, r in holes:
            section -= math.pi*r**2
            perimeter += math.tau*r
            walls.append(dict(axis=[0, 0, -1], point=[x, y, 2], radius=r,
                              bounds=[x-r, y-r, 0, x+r, y+r, h], orientation=-1))
        volume, area = section*h, 2*section + perimeter*h
    return (dict(bounds=bounds, planes=len(planes), plane_data=planes, cylinders=walls),
            dict(solid=True, faces=len(planes)+len(walls), edges=edges,
                 area_mm2=round(area, 3), volume_mm3=round(volume, 3)))


class Profiles(unittest.TestCase):
    def test_fixed_defaults(self):
        for shape in SHAPES:
            with self.subTest(shape=shape):
                geometry, body = fixture(shape)
                geometry["plane_data"].reverse()
                geometry["bounds"][2] -= 0.005
                self.assertIsNone(verify(shape, geometry, body))

    def test_split_revolve(self):
        geometry, body = fixture("revolve")
        walls = geometry["cylinders"]
        for face in walls.copy():
            other = deepcopy(face)
            other["bounds"][1] = face["bounds"][4] = 0
            walls.append(other)
            body["faces"] += 1
            body["edges"] += 4
            self.assertIsNone(verify("revolve", geometry, body))
        geometry["plane_data"] *= 2
        geometry["planes"] = 4
        body.update(faces=8, edges=16)
        self.assertIsNone(verify("revolve", geometry, body))
        walls[0] = deepcopy(walls[2])
        with self.assertRaises(ValueError):
            verify("revolve", geometry, body)

    def test_mirrored_trapezoid(self):
        geometry, body = fixture("extrude")
        for face in geometry["plane_data"]:
            face["axis"][1] *= -1
            face["point"][1] = 40-face["point"][1]
        with self.assertRaises(ValueError):
            verify("extrude", geometry, body)

    def test_body_and_planes(self):
        for shape in SHAPES:
            geometry, body = fixture(shape)
            for key in body:
                with self.subTest(shape=shape, key=key), self.assertRaises(ValueError):
                    verify(shape, geometry, dict(body, **{key: body[key]+1}))
            geometry["plane_data"][0] = geometry["plane_data"][1]
            with self.assertRaises(ValueError):
                verify(shape, geometry, body)

    def test_walls(self):
        for shape in SHAPES:
            for change in (dict(point=[1, 1, 1]), dict(axis=[0, 1, 0]),
                           dict(radius=math.nan), dict(orientation=True), dict(bounds=[0]*6)):
                geometry, body = fixture(shape)
                geometry["cylinders"][0].update(change)
                with self.subTest(shape=shape, change=change), self.assertRaises(ValueError):
                    verify(shape, geometry, body)
        geometry, body = fixture("plate")
        geometry["cylinders"][1] = geometry["cylinders"][0]
        with self.assertRaises(ValueError):
            verify("plate", geometry, body)

    def test_missing_and_malformed(self):
        geometry, body = fixture("arc_extrude")
        for args in (("other", geometry, body), ("arc_extrude", {}, body),
                     ("arc_extrude", geometry, None), ("arc_extrude", dict(geometry, planes=4.0), body)):
            with self.assertRaises(ValueError):
                verify(*args)


if __name__ == "__main__":
    unittest.main()
