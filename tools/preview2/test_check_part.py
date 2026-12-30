"""Cross-engine checks and equal-volume counterexample, without NX."""
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import check_part
import cylinder_fixture


class CrossCheck(unittest.TestCase):
    def setUp(self):
        self.raw = (HERE / "flange.json").read_bytes()
        self.data = dict(units="mm", bounds=[-40,-40,0,40,40,10], volume_mm3=41186.279688562194,
                         solid_count=1, face_count=8, cylinders=cylinder_fixture.cylinders())
        self.front = dict(bounds_mm=self.data["bounds"], volume_mm3=self.data["volume_mm3"],
                          cylinders=cylinder_fixture.cylinders()[::-1])
        self.read = self.enterContext(patch.object(check_part.build, "reopen", return_value=self.data))

    def test_offline_matches_reopen_without_starting_nx(self):
        import math
        shaft = dict(units="mm", bounds=[0,-10,-10,30,10,10], volume_mm3=1720*math.pi,
                     solid_count=1, face_count=5, cylinders=[[0,0,20,0,10,1], [0,0,12,10,30,1]])
        axis = dict(bounds_mm=shaft["bounds"], volume_mm3=shaft["volume_mm3"],
                    cylinders=shaft["cylinders"][::-1])
        with patch("subprocess.Popen", side_effect=AssertionError("no process")):
            for raw, measured, front in ((self.raw, self.data, self.front),
                                         ((HERE / "shaft.json").read_bytes(), shaft, axis)):
                self.read.return_value = measured
                for preview in (None, front, dict(front, cylinders=[])):
                    expected = check_part.check(raw, None, None, front=preview)
                    self.read.reset_mock()
                    self.assertEqual(check_part.compare(raw, measured, front=preview), expected)
                    self.read.assert_not_called()

    def test_offline_missing_or_invalid_evidence(self):
        self.assertEqual(check_part.compare(b"{}", self.data)["status"], "rejected")
        for measured in (None, {}, dict(self.data, units="in")):
            self.assertEqual(check_part.compare(self.raw, measured)["error"], "geometry_mismatch")
        self.read.assert_not_called()

    def test_failed_reopen_still_rejects(self):
        self.read.side_effect = OSError()
        result = check_part.check(self.raw, None, None, front=self.front)
        self.assertEqual(result["status"], "rejected")
        self.assertEqual(result["error"], "reopen_failed")
        self.read.assert_called_once_with(None, None)

    def test_unordered(self):
        result = check_part.check(self.raw, None, None, front=self.front)
        self.assertEqual(result["status"], "verified")
        self.assertTrue(result["compared_front"])
        self.assertEqual([r["pcd_mm"] for r in result["holes"]], [60]*4)

    def test_same_volume_and_box_wrong_pitch(self):
        for row in self.data["cylinders"][2:]:
            row[0] *= 28/30
            row[1] *= 28/30
        result = check_part.check(self.raw, None, None)
        self.assertEqual(result["status"], "mismatch")

    def test_opposite_tolerance_edges(self):
        # Both sets pass the nominal test independently but differ by 0.0016 mm.
        self.data["cylinders"][2][2] += .0008
        self.front["cylinders"][-3][2] -= .0008
        self.assertEqual(check_part.check(self.raw, None, None)["status"], "verified")
        self.assertEqual(check_part.check(self.raw, None, None, front=self.front)["error"], "front_mismatch")

    def test_invalid_plan_never_opens_part(self):
        self.assertEqual(check_part.check(b"{}", None, None)["status"], "rejected")
        self.read.assert_not_called()

    def test_missing_face_evidence_fails_closed(self):
        del self.data["cylinders"]
        self.assertEqual(check_part.check(self.raw, None, None)["status"], "mismatch")
