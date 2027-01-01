# SPDX-License-Identifier: LicenseRef-NXAK-Personal-1.1
import copy
import math
import unittest

import background_shapes as shapes
from recovery775 import suggest


def sample():
    """Coincident cutter caps. Failure metadata in these tests is synthetic."""
    steps = [dict(op="box", l=80, w=40, h=12),
             dict(op="cylinder", mode="subtract", origin=[30, 20, 0], d=8, h=12)]
    return dict(shape="compound", params=dict(steps=steps, expected_mm3=80*40*12-math.pi*16*12))


def failed(request, **overrides):
    status = dict(state="failed", stage="runner", task_id="a"*32, diagnostic="runner_failed",
                  failed_operation=2, artifact_exists=False, request_digest=shapes.digest(request),
                  retry_allowed=False)
    return dict(status, **overrides)


class Recovery(unittest.TestCase):
    def test_candidate(self):
        req = sample()
        before = copy.deepcopy(req)
        result = suggest(req, failed(req))
        self.assertEqual(req, before)
        fixed = result["candidate_request"]
        self.assertEqual(shapes.digest(fixed), result["candidate_digest"])
        self.assertEqual(shapes.digest(req), result["source_digest"])
        self.assertTrue(result["requires_review"])
        self.assertFalse(result["submitted"] or result["nx_executed"] or result["retry_allowed"])
        self.assertEqual(result["proof"]["clearances_mm"], [0, 0])
        before["params"]["steps"][1].update(origin=[30, 20, -1], h=14)
        self.assertEqual(fixed, before)
        self.assertIsNone(suggest(fixed, failed(fixed)))

    def test_reverse_axis(self):
        req = sample()
        req["params"]["steps"][1].update(origin=[80, 20, 6], dir=[-3, 0, 0], h=80)
        req["params"]["expected_mm3"] = 80*40*12-math.pi*16*80
        result = suggest(req, failed(req))
        self.assertEqual(result["proof"]["axis"], "X")
        self.assertEqual(result["candidate_request"]["params"]["steps"][1]["origin"], [81, 20, 6])

    def test_slanted_end_disks(self):
        req = sample()
        steps = req["params"]["steps"]
        steps[0] = dict(op="extrude", vertices=[[0, 0], [80, 0], [80, 40], [0, 40]], distance=12)
        steps[1].update(origin=[30, 20, 0], dir=[3, 0, 4], h=15)
        req["params"]["expected_mm3"] = 80*40*12-math.pi*16*15
        self.assertIsNone(suggest(req, failed(req)))
        steps[1].update(origin=[28.125, 20, -2.5], h=21.25)
        result = suggest(req, failed(req))
        tool = result["candidate_request"]["params"]["steps"][1]
        self.assertEqual(tool["origin"], [27.375, 20, -3.5])
        self.assertEqual(tool["h"], 23.75)
        self.assertAlmostEqual(result["proof"]["cap_radius_projection_mm"], 2.4)

    def test_side_clearance(self):
        req = sample()
        stock, tool = req["params"]["steps"]
        stock.update(l=40)
        tool.update(d=6)
        req["params"]["expected_mm3"] = 40*40*12-math.pi*9*12
        # NX 1872 failed at step 2 for the x=3 tangent placement.
        for x in (3, 37, 3.000001, 2, -10, 55):
            with self.subTest(x=x):
                tool.update(origin=[x, 20, 0])
                self.assertIsNone(suggest(req, failed(req)))
        tool.update(origin=[3.01, 20, 0])
        self.assertIsNotNone(suggest(req, failed(req)))
        stock.update(origin=[10, -10, 5])
        tool.update(origin=[30, -10, 14], dir=[0, 1, 0], h=40)
        self.assertIsNone(suggest(req, failed(req)))
        tool.update(origin=[30, -10, 11])
        self.assertEqual(suggest(req, failed(req))["proof"]["axis"], "Y")

    def test_ellipse_and_polygon_sides(self):
        req = sample()
        steps = req["params"]["steps"]
        tool = steps[1]
        # X semi-axis is 5, not 4. Check both the entry and the exit.
        tool.update(dir=[3, 0, 4], h=21.25)
        for x in (5, 66):
            tool.update(origin=[x-1.875, 20, -2.5])
            self.assertIsNone(suggest(req, failed(req)))
        vertices = [[0, 0], [0, 40], [80, 0]]
        steps[0] = dict(op="extrude", vertices=vertices, distance=12)
        req["params"]["expected_mm3"] = 80*40*6-math.pi*16*15
        for polygon in (vertices, vertices[::-1]):
            steps[0]["vertices"] = polygon
            tool.update(origin=[28.125, 20, -2.5])
            self.assertIsNone(suggest(req, failed(req)))
            tool.update(origin=[8.125, 10, -2.5])
            self.assertIsNotNone(suggest(req, failed(req)))

    def test_intact_stock_required(self):
        req = sample()
        steps = req["params"]["steps"]
        steps.append(copy.deepcopy(steps[1]))
        self.assertIsNone(suggest(req, failed(req, failed_operation=3)))
        steps.pop()
        steps[0] = dict(op="extrude", vertices=[[0, 0], [80, 0], [80, 40], [0, 40]],
                        distance=12, holes=[[30, 20, 10]])
        req["params"]["expected_mm3"] -= math.pi*25*12
        self.assertIsNone(suggest(req, failed(req)))

    def test_unsafe(self):
        req = sample()
        for change in (dict(state="unknown"), dict(state="interrupted"), dict(state="completed"),
                       dict(stage="launch"), dict(diagnostic="license_server_unreachable"),
                       dict(failed_operation=1), dict(failed_operation=True), dict(failed_operation=3),
                       dict(artifact_exists=True), dict(artifact_exists=0), dict(artifact_sha256="b"*64),
                       dict(request_digest="c"*64)):
            self.assertIsNone(suggest(req, failed(req, **change)))
        for key in ("artifact_exists", "failed_operation", "request_digest"):
            status = failed(req)
            del status[key]
            self.assertIsNone(suggest(req, status))

    def test_other_operations(self):
        req = sample()
        for change in (dict(mode="unite"), dict(mode="intersect"), dict(h=11.999999999999),
                       dict(origin=[30, 20, 1]), dict(dir=[0, 0, 0])):
            doc = copy.deepcopy(req)
            doc["params"]["steps"][1].update(change)
            self.assertIsNone(suggest(doc, failed(doc)))
        req["params"]["steps"].append(dict(op="box", mode="unite", l=40, w=30, h=13))
        self.assertIsNone(suggest(req, failed(req)))
