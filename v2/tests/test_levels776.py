# SPDX-License-Identifier: LicenseRef-NXAK-Personal-1.1
import unittest

import levels776 as levels


def level(z=1, name="A", tol=.02):
    return dict(id=name, z_mm=z, tolerance_mm=tol, estimated=False)


def face(z=1):
    return dict(kind="Planar", uf_type=22, bounds=[0, 0, z, 4, 4, z],
                point=[10, 10, z], axis=[0, 0, 1], sign=1)


def data(*faces):
    return dict(units="mm", consistency_faults=0, body_count=1,
                bounds_mm=[-5, -5, -5, 5, 5, 5], faces=list(faces) or [face()])


class LevelsTest(unittest.TestCase):
    def test_validate(self):
        rows = [level(4, "顶", .25), level(-2)]
        copy = levels.validate(rows)
        self.assertEqual(rows, copy)
        copy[0]["id"] = "changed"
        self.assertEqual(rows[0]["id"], "顶")
        for bad in (None, [], tuple(rows), [level(i, str(i)) for i in range(33)],
                    [level(), level(2)], [level(1), level(1.04, "B")],
                    [level(1.03, "B"), level()], [level(True)], [level(float("nan"))],
                    [level(name="")], [level(name="A\n")], [level(name="a"*65)],
                    [dict(level(), estimated=0)], [dict(level(), estimated=True)],
                    [dict(level(), extra=True)], [level(tol=True)], [level(tol=.250001)],
                    [level(tol=0)], [level(tol=float("inf"))]):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                levels.validate(bad)

    def test_groups(self):
        one = face()
        two = dict(face(1.000000001), axis=[0, 0, -1], sign=-1)
        other = dict(kind="Cylindrical", uf_type=16)
        wall = dict(face(), axis=[0, 1, 0], bounds=[0, 0, -1, 4, 0, 4])
        spec = [level(), level(-1, "B")]
        proof = levels.verify(spec, data(two, wall, other, one, face(-1), face(3)))
        self.assertTrue(proof["verified"])
        self.assertEqual(proof["matches"][0]["face_count"], 2)
        self.assertEqual(proof["matches"][0]["max_error_mm"], 1e-9)
        self.assertEqual(proof, levels.verify(spec, data(one, two, face(-1))))
        self.assertFalse(levels.verify(spec, data(wall, other))["verified"])

    def test_exact_tolerance_and_ambiguity(self):
        self.assertTrue(levels.verify([level()], data(face(1.02)))["verified"])
        for faces in ([face(1.020000001)], [face(.99), face(1)],
                      [face(1.02), face(1.020000001)]):
            proof = levels.verify([level()], data(*faces))
            self.assertFalse(proof["verified"])
            self.assertEqual(proof["matches"], [])
            self.assertEqual(proof["issues"][0]["id"], "A")

    def test_invalid_survey(self):
        for bad in (None, dict(units="inch"), dict(data(), body_count=True),
                    dict(data(), body_count=2), dict(data(), consistency_faults=False),
                    dict(data(), consistency_faults=1), dict(data(), faces=[]),
                    dict(data(), units="inch"), data(dict(face(), sign=True)),
                    data(dict(face(), uf_type=16)), data(dict(face(), axis=[0, 0, 0])),
                    data(dict(face(), axis=[0, 1, 0])), data(dict(face(), point=[0, 0, 1.01])),
                    data(dict(face(), bounds=[0, 0, 1, 4, 4, 2])), data(face(10)),
                    data(dict(face(), bounds=[0, 0, 1, 4, 4, float("nan")]))):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                levels.verify([level()], bad)
