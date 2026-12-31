"""Offline UF face and body fixtures for the embedded shape probe."""
from pathlib import Path
import sys
from types import SimpleNamespace as Obj
import unittest
from unittest.mock import Mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
from shape_probe import geometry


PLANE = (22, [0, 0, 0], [0, 0, 1], None, None, None, 1)


def cylinder(point, axis, radius, bounds, sign):
    return (16, point, axis, bounds, radius, 0, sign)


class ShapeProbe(unittest.TestCase):
    def setUp(self):
        self.data = []
        self.box = Mock(return_value=(-40, -40, 0, 40, 40, 10))
        self.body = Obj(Tag=150, IsSolidBody=True,
                        GetFaces=lambda: [Obj(Tag=i) for i in range(len(self.data))])
        self.part = Obj(Bodies=[self.body])
        self.uf = Obj(ModlGeneral=Obj(AskBoundingBox=self.box),
                      Modeling=Obj(AskFaceData=lambda tag: self.data[tag]))

    def inspect(self):
        return geometry(self.part, self.uf)

    def test_box(self):
        self.data = [PLANE] * 6
        self.assertEqual(self.inspect(), {"planes": 6, "cylinders": [],
                                         "plane_data": [{"axis": [0,0,1], "point": [0,0,0]}]*6,
                                         "bounds": [-40, -40, 0, 40, 40, 10]})
        self.box.assert_called_once_with(150)

    def test_stepped_shaft(self):
        self.box.return_value = (0, -10, -10, 80, 10, 10)
        self.data = [PLANE, cylinder((0, 0, 0), (4, 0, 0), 10, (0, -10, -10, 30, 10, 10), 1),
                     PLANE, cylinder([30, 0, 0], [-2, 0, 0], 5, [30, -5, -5, 80, 5, 5], 1), PLANE]
        result = self.inspect()
        self.assertEqual(result["planes"], 3)
        self.assertEqual([c["axis"] for c in result["cylinders"]], [[1, 0, 0], [-1, 0, 0]])
        self.assertEqual(result["cylinders"][1], {"axis": [-1, 0, 0], "point": [30, 0, 0],
                         "radius": 5.0, "bounds": [30, -5, -5, 80, 5, 5], "orientation": 1})

    def test_flange(self):
        self.data = [PLANE, PLANE]
        for x, y, r, sign in [(0, 0, 40, 1), (0, 0, 15, -1), (30, 0, 4, -1), (0, 30, 4, -1),
                              (-30, 0, 4, -1), (0, -30, 4, -1)]:
            self.data.append(cylinder([x, y, 5], [0, 0, -1], r, [x-r, y-r, 0, x+r, y+r, 10], sign))
        result = self.inspect()
        self.assertEqual(result["planes"], 2)
        self.assertEqual([c["orientation"] for c in result["cylinders"]], [1]+[-1]*5)
        self.assertEqual(result["cylinders"][3]["point"], [0, 30, 5])

    def test_invalid_body_or_surface(self):
        self.data = [PLANE] * 6
        for group in ([], [self.body]*2, [Obj(IsSolidBody=False)], [self.body, Obj(IsSolidBody=False)]):
            with self.assertRaises(ValueError):
                geometry(Obj(Bodies=group), self.uf)
        self.data = [(17, *PLANE[1:])]
        with self.assertRaises(ValueError):
            self.inspect()
        self.data = []
        with self.assertRaises(ValueError):
            self.inspect()
        self.data = [PLANE] * 6
        self.box.return_value = [0]*6
        with self.assertRaises(ValueError):
            self.inspect()

    def test_invalid_cylinders(self):
        for index, value in [(1, [0, 1]), (1, [0, float("nan"), 0]), (2, [0]*3),
                             (2, [1, 2, float("inf")]), (3, [0]*6), (4, 0), (4, float("inf")),
                             (4, True), (6, True), (6, 0)]:
            row = list(cylinder([0]*3, [3, 4, 0], 10, self.box.return_value, 1))
            row[index] = value
            self.data = [PLANE, PLANE, row]
            with self.subTest(index=index, value=value), self.assertRaises(ValueError):
                self.inspect()


if __name__ == "__main__":
    unittest.main()
