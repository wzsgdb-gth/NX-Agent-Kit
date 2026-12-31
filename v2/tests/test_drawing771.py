"""Offline evidence and acceptance checks for image-driven modeling."""

import ast
from pathlib import Path
import unittest

import drawing771 as drawing


def sheet():
    return {
        "title": "Plate 01", "units": "mm", "views": ["Top", "Section A-A"],
        "dimensions": {
            "L": {"mm": 100, "view": "Top", "source": "marked"},
            "half_L": {"mm": 50, "view": "Top", "source": "derived"},
            "off": {"mm": -1.5, "view": "Section A-A", "source": "estimated"},
        },
        "assumptions": ["按剖面估计偏移量。"], "unresolved": [],
    }


class Evidence(unittest.TestCase):
    def test_python37(self):
        ast.parse(Path(drawing.__file__).read_bytes(), feature_version=(3, 7))

    def test_returns_fresh_values(self):
        source = sheet()
        values = drawing.validate_drawing(source)
        self.assertEqual(values, dict(L=100, half_L=50, off=-1.5))
        values["L"] = 0
        self.assertEqual(source, sheet())

    def test_evidence_needed(self):
        for change in ({"views": ["Top"]}, {"assumptions": []},
                       {"unresolved": ["Thickness?"]}, {"units": "cm"},
                       {"missing": 3}, {"views": ["Top", "Section A-A", "TOP"]}):
            with self.subTest(change=change), self.assertRaises(ValueError):
                drawing.validate_drawing(dict(sheet(), **change))
        source = sheet()
        del source["dimensions"]["off"]
        drawing.validate_drawing(dict(source, assumptions=[]))

    def test_text_limits(self):
        for change in ({"title": " "}, {"title": "汉字"}, {"title": "a"*65},
                       {"views": ["Top", "Section A-A", "主视"]},
                       {"views": ["Top", "Section A-A", "v"*33]},
                       {"assumptions": [""]}, {"assumptions": ["a\nb"]},
                       {"assumptions": "a"}, {"assumptions": ["a"]*9},
                       {"assumptions": ["a"*97]}):
            with self.subTest(change=change), self.assertRaises(ValueError):
                drawing.validate_drawing(dict(sheet(), **change))

    def test_bad_references_and_values(self):
        invalid = [dict(mm=x) for x in (True, None, {}, "2", float("inf"), float("nan"),
                                        -10001, 10001, 10**4096)]
        for change in invalid + [dict(source="read"), dict(view=[]), dict(extra="")]:
            source = sheet()
            source["dimensions"]["L"].update(change)
            with self.assertRaises(ValueError):
                drawing.validate_drawing(source)
        for key in ("pi", "1a", "d-1", "u"*33, "$v", "a.b"):
            source = sheet()
            source["dimensions"][key] = source["dimensions"]["L"]
            with self.assertRaises(ValueError):
                drawing.validate_drawing(source)

    def test_count_bounds(self):
        source = sheet()
        source["dimensions"] = {"d%d" % i: source["dimensions"]["L"] for i in range(128)}
        self.assertEqual(len(drawing.validate_drawing(source)), 128)
        source["dimensions"]["extra"] = source["dimensions"]["d0"]
        with self.assertRaises(ValueError):
            drawing.validate_drawing(source)


class Target(unittest.TestCase):
    def setUp(self):
        self.target = dict(size_mm=[100, 20, 5], volume_mm3=9000)
        self.actual = dict(bounds_mm=[-50, -1, 2, 50, 19, 7], volume_mm3=9000, operations=8)

    def test_preflight_and_translated_bounds(self):
        self.assertIsNone(drawing.check_target(self.target))
        self.assertIsNone(drawing.check_target(self.target, self.actual))
        drawing.check_target(dict(size_mm=self.target["size_mm"]), self.actual)

    def test_reject_malformed_or_impossible_targets(self):
        for bad in (None, [], {}, dict(size_mm=[2, 2]), dict(size_mm=[1, 2, True]),
                    dict(size_mm=[1, -2, 0]), dict(size_mm=[1, 2, 20001]),
                    dict(self.target, volume_mm3=10001), dict(self.target, volume_mm3=None),
                    dict(self.target, units="mm"), dict(self.target, volume_mm3=float("nan"))):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                drawing.check_target(bad)

    def test_volume_and_span_tolerances(self):
        drawing.check_target(self.target, dict(self.actual, volume_mm3=9000.08))
        for v in (False, None, "9000", 9000.1, 8999.9, float("nan")):
            with self.assertRaises(ValueError):
                drawing.check_target(self.target, dict(self.actual, volume_mm3=v))
        for i in range(6):
            bounds = list(self.actual["bounds_mm"])
            bounds[i] += .01
            drawing.check_target(self.target, dict(self.actual, bounds_mm=bounds))
            bounds[i] += .0001
            with self.assertRaises(ValueError):
                drawing.check_target(self.target, dict(self.actual, bounds_mm=bounds))

    def test_invalid_measurement(self):
        for bad in ([], {}, dict(bounds_mm=self.actual["bounds_mm"]),
                    dict(self.actual, bounds_mm=[-1, 2]),
                    dict(self.actual, bounds_mm=[-50, -1, True, 50, 19, 6]),
                    dict(self.actual, bounds_mm=[50, -1, 2, -50, 19, 7])):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                drawing.check_target(self.target, bad)
