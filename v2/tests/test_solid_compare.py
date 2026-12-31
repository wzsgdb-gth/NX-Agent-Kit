"""Compare synthetic metric snapshots without NX, disk access or an SDK."""
from copy import deepcopy
from unittest import TestCase

from solid_compare import compare


def body(tag, **changes):
    return dict({"tag": str(tag), "name": "private body", "solid": True,
                 "faces": 6, "edges": 12, "volume_mm3": 1000.001,
                 "area_mm2": 600.012, "mass_kg": 0.007852}, **changes)


def report(*rows):
    return dict(count=len(rows), bodies=list(rows))


class SolidCompare(TestCase):
    def check(self, left, right, equal, *, geometry=True, mass=True, names=True):
        before = deepcopy((left, right))
        for a, b in ((left, right), (right, left)):
            result = compare(a, b)
            expected = dict(equal=equal, geometry_equal=geometry, mass_equal=mass,
                            names_equal=names, left_count=a["count"], right_count=b["count"])
            self.assertEqual(result, expected)  # No per-body tags or names in the report.
            for key in expected:
                self.assertIs(type(result[key]), type(expected[key]))
            self.assertEqual((left, right), before)

    def test_session_tags_and_order(self):
        a = body(101)
        b = body(102, name="测试件", volume_mm3=2000, mass_kg=0.0123)
        self.check(report(a, b), report(dict(b, tag="991"), dict(a, tag="992")), True)
        self.check(report(), report(), True)
        self.check(report(), report(a), False, geometry=False, mass=False, names=False)

    def test_multiplicity_even_with_same_set_and_count(self):
        a = body(1)
        b = body(2, edges=13)
        self.check(report(a, b, dict(a, tag="3")), report(a, b, dict(b, tag="3")),
                   False, geometry=False, mass=False, names=False)

    def test_exact_measurements_and_topology(self):
        for field, value in (("faces", 7), ("edges", 11), ("volume_mm3", 1000.002),
                             ("area_mm2", 600.013)):
            with self.subTest(field=field):
                self.check(report(body(1)), report(body(1, **{field: value})),
                           False, geometry=False, mass=False, names=False)
        self.check(report(body(1)), report(body(1, mass_kg=0.007853)), False, mass=False)
        self.check(report(body(1)), report(body(1, name="Private body")), False, names=False)

    def test_attributes_must_follow_geometry(self):
        a = body(1)
        b = body(2, faces=8, name="other", mass_kg=0.003)
        self.check(report(a, b), report(dict(a, name=b["name"]), dict(b, name=a["name"])),
                   False, names=False)
        self.check(report(a, b), report(dict(a, mass_kg=b["mass_kg"]), dict(b, mass_kg=a["mass_kg"])),
                   False, mass=False)

    def test_same_geometry_preserves_name_and_mass_pair(self):
        a = body(1)
        b = body(2, name="other", mass_kg=0.003)
        # Both projections match, but neither complete row matches.
        self.check(report(a, b), report(dict(a, name=b["name"]), dict(b, name=a["name"])), False)

    def test_invalid_input_on_either_side_before_comparison(self):
        valid = report()
        for bad in (dict(count=True, bodies=[body(1)]), report(body(1), body(1)),
                    report(body(0)), report(body(1, solid=False)), report(body(1, mass_kg=float("nan"))),
                    dict(report(body(1)), total={}), report(*(body(i) for i in range(1, 34)))):
            for left, right in ((valid, bad), (bad, valid)):
                with self.subTest(left=left["count"], right=right["count"]), self.assertRaises(ValueError):
                    compare(left, right)
