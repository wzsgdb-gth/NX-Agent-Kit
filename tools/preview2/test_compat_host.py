"""Offline tests. Never launch an NX host."""
import json
import math
from pathlib import Path
import subprocess
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import compat_host


class Host(unittest.TestCase):
    def setUp(self):
        self.run = self.enterContext(patch.object(compat_host.subprocess, "run"))
        self.root = Path(__file__).resolve().parent / "NX install"
        self.part = self.root.parent / "test copy.prt"
        self.measured = {"volume_mm3": 13110 * math.pi, "bounds_mm": [-40,-40,0,40,40,10]}
        self.holes = [dict(center_mm=xy, diameter_mm=8, pcd_mm=60)
                      for xy in ([30,0], [0,30], [-30,0], [0,-30])]
        self.end = b"PASS normal rolled_back_preview no saved part or live endpoint"
        self.out = (b"measured " + repr(self.measured).encode() + b"\r\nverified holes "
                    + repr(self.holes).encode() + b"\r\n" + self.end + b"\r\n")

    def invoke(self, output, code=0):
        self.run.return_value = subprocess.CompletedProcess([], code, output, b"")
        return compat_host.run_host(self.root, self.part)

    def test_verified_no_paths(self):
        evidence = self.invoke(str(self.part).encode() + b"\n" + self.out)
        self.assertEqual(evidence["status"], "rolled_back")
        self.assertIs(evidence["compared_front"], True)
        self.assertIs(evidence["saved_part"], False)
        self.assertIs(evidence["live_endpoint"], False)
        self.assertEqual(evidence["hole_count"], 4)
        self.assertEqual(evidence["volume_mm3"], self.measured["volume_mm3"])
        self.assertNotIn(self.part.name, json.dumps(evidence))
        self.run.assert_called_once()
        args = self.run.call_args.args[0]
        self.assertEqual(args[:4], [sys.executable, "-I", "-S", "-B"])
        self.assertEqual(Path(args[4]), Path(__file__).resolve().with_name("verify_front.py"))
        self.assertEqual(args[5:], ["--root", str(self.root), "--dispatch", "--mode",
                                    "normal", "--compare-part", str(self.part)])

    def test_ambiguous_or_missing_evidence(self):
        for out in (b"", self.end, self.out * 2, self.out + b"failed",
                    self.out.replace(b"normal", b"switch"),
                    self.out.replace(b"measured ", b"unknown "),
                    self.out.replace(b"verified holes ", b"missing "),
                    self.out.replace(repr(self.holes).encode(), b"[]"),
                    self.out.replace(repr(self.measured).encode(), b"invalid")):
            with self.subTest(out=out[:30]), self.assertRaises(RuntimeError):
                self.invoke(out)

    def test_failure_does_not_retry(self):
        with self.assertRaises(RuntimeError):
            self.invoke(self.out, code=1)
        self.run.assert_called_once()
        self.run.reset_mock()
        self.run.side_effect = subprocess.TimeoutExpired(["verify_front"], 1)
        with self.assertRaises(RuntimeError):
            compat_host.run_host(self.root, self.part)
        self.run.assert_called_once()

    def test_absolute_paths_required(self):
        for root, part in ((Path("NX"), self.part), (self.root, Path("copy.prt")),
                           (self.root, self.part.with_suffix(".txt"))):
            with self.assertRaises(ValueError):
                compat_host.run_host(root, part)
        self.run.assert_not_called()


if __name__ == "__main__":
    unittest.main()
