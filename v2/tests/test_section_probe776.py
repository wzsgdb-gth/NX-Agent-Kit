# SPDX-License-Identifier: LicenseRef-NXAK-Personal-1.1
"""Synthetic UF ray fixtures. These tests do not use a recipe or start NX."""
from copy import deepcopy
from types import SimpleNamespace as NS
from unittest import TestCase

import section_probe776 as probe


def spec(**changes):
    return dict(dict(origin=[5, 0, 0], axis=[2, 0, 0], up=[0, 1, 0], offsets=[2, 3, 9]), **changes)


class Model:
    def TraceARay(self, n, tags, pt, axis, transform, limit):
        points = {2: [0, 4, 6, 10], 3: [0, 5, 10], 9: []}[pt[1]]
        return len(points), [NS(HitBody=7, HitPoint=[x, pt[1], 0.],
                                HitNormal=[0, 1, 0] if x == 5 else [1, 0, 0])
                             for x in (points if axis[0] > 0 else reversed(points))]

    def AskPointContainment(self, pt, tag):
        x = pt[0]
        if pt[1] == 9:
            return 2
        if x in (0, 4, 6, 10):
            return 3
        return 1 if 0 < x < 4 or 6 < x < 10 else 2


def extract(model):
    uf = NS(Modeling=model, ModlGeneral=NS(AskBoundingBox=lambda _: [0, 0, -1, 10, 6, 1]))
    nx = NS(BasePart=NS(Units=NS(Millimeters=1)), UF=NS(UFSession=NS(GetUFSession=lambda: uf)))
    part = NS(Tag=1, ComponentAssembly=NS(RootComponent=None), PartUnits=1,
              Bodies=[NS(Tag=7, IsSolidBody=True)])
    return probe.extract(nx, NS(Parts=NS(Work=part, Display=part)), spec())


class SectionRows(TestCase):
    def test_bounded_frame(self):
        for change in [dict(axis=[0, 0, 0]), dict(up=[1, 0, 0]), dict(offsets=[]),
                       dict(offsets=[0, 0]), dict(offsets=list(range(65))), dict(offsets=[True]),
                       dict(origin=[0, 0, float("inf")]), dict(recipe={})]:
            with self.subTest(change=change), self.assertRaises(ValueError):
                probe.validate(spec(**change))

    def test_signed_spans_empty_and_tangent(self):
        result = extract(Model())
        self.assertTrue(probe.verify_report(spec(), result))
        a, tangent, empty = result["rows"]
        self.assertEqual(a["intervals"], [[-5, -1], [1, 5]])
        self.assertEqual(tangent["reason"], "tangent_or_boundary")
        self.assertTrue(tangent["uncertain"])
        self.assertIsNone(tangent["error_mm"])
        self.assertEqual(empty["intervals"], [])
        self.assertFalse(empty["uncertain"])
        self.assertTrue(result["uncertain"])

    def test_ray_mismatch_and_overflow(self):
        class Shift(Model):
            def TraceARay(self, n, tags, pt, axis, transform, limit):
                count, hits = super().TraceARay(n, tags, pt, axis, transform, limit)
                if hits and axis[0] < 0:
                    hits[0].HitPoint[0] += .05
                return count, hits

        self.assertEqual(extract(Shift())["rows"][0]["reason"], "ray_disagreement")
        model = Model()
        model.TraceARay = lambda *args: (65, [])
        result = extract(model)
        self.assertIsNone(result["max_error_mm"])
        self.assertTrue(all(row["reason"] == "hit_limit" for row in result["rows"]))

    def test_containment_is_independent(self):
        model = Model()
        model.AskPointContainment = lambda *args: 2
        self.assertEqual(extract(model)["rows"][0]["reason"], "containment_mismatch")

    def test_rejects_malformed_evidence(self):
        report = extract(Model())
        for path, field, value in [
            ([], "uncertain", False), ([], "max_error_mm", True), ([], "method", "estimated"),
            (["spec"], "axis", [0, 0, 1]), (["rows", 0], "offset", 3),
            (["rows", 0], "intervals", [[0, 3], [1, 5]]), (["rows", 0], "intervals", [[1, 2]]*33),
            (["rows", 1], "intervals", [[1, 2]]), (["rows", 1], "uncertain", False),
            (["rows", 0], "error_mm", float("nan")), (["rows", 1], "reason", "made up"),
        ]:
            modified = deepcopy(report)
            target = modified
            for node in path:
                target = target[node]
            target[field] = value
            with self.subTest(field=field, value=value), self.assertRaises(ValueError):
                probe.verify_report(spec(), modified)
