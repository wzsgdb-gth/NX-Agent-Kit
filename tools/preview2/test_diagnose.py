import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import diagnose as diag


class Diagnostics(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name).resolve()
        self.row = dict(root=str(self.root), product_version="test")
        self.bin = self.root / "NXBIN"
        self.bin.mkdir()
        (self.bin / "run_journal.exe").touch()

    def test_doc_boundary(self):
        ref = self.bin / "managed"
        ref.mkdir()
        for name in ["NXOpen.dll", "NXOpen.Utilities.dll"]:
            (ref / name).touch()
        (ref / "NXOpen.xml").write_bytes(b" " * 131068 + b'name="P:NXOpen.Part.Bodies"')
        self.assertEqual(diag.documentation(self.root),
                         {"Part.Bodies": "documented", "BasePart.PartUnits": "unknown"})

    def test_background_independent(self):
        with patch.object(diag.probe, "status") as check, patch.object(subprocess, "run") as run:
            r = diag.diagnose(self.row, None, "select_session")
            check.assert_not_called()
            run.assert_not_called()
            self.assertEqual(r["background"]["execution"], "not_run")
            self.assertTrue(r["background"]["runner_present"])
            self.assertFalse(r["foreground"]["connected"])

    def test_cross_installation(self):
        scan = dict(suggested_root=None, running_count=1, installations=[self.row],
                    next_action="resolve_session_mismatch")
        raw = json.dumps(dict(scan=scan, processes=[dict(path="other",pid=9)])).encode()
        with patch.object(subprocess, "run") as run:
            run.return_value.stdout = raw
            self.assertIsNone(diag.probe.detect(self.root)[0])
            self.assertEqual(diag.probe.detect(self.root, separate=True),
                             (self.row, None, "resolve_session_mismatch"))

    def test_receipt(self):
        for version, expected in [([3,7,1], "empty_session_verified"), ([True,7,1], "unconfirmed")]:
            def respond(*_, cwd, **kwargs):
                (cwd / "result.json").write_text(json.dumps({"session":True,"python":version}))
            with patch.object(subprocess,"run",side_effect=respond):
                self.assertEqual(diag.background_probe(self.root)["execution"],expected)
        with patch.object(subprocess,"run",side_effect=subprocess.TimeoutExpired("nx",90)) as run:
            self.assertEqual(diag.background_probe(self.root)["execution"],"timeout")
            run.assert_called_once()

    def observe(self, heartbeat, counts, after=None):
        find = dict(partial=False,candidates=[dict(protocol=2,pid_hint=3,profile="test")])
        with patch.object(diag.probe.session,"discover",return_value=find),                 patch.object(diag.probe.session,"Session") as client:
            client.return_value.ask.side_effect = [{"result":r} for r in [heartbeat,counts,after or heartbeat]]
            return diag.diagnose(self.row,3)["foreground"]

    def test_units_and_identity(self):
        h = dict(connected=True, work_part=True, work_part_tag="8", session_pid=3)
        c = dict(connected=True, work_part=True, body_count=0, work_part_tag="8")
        for unit in ("mm","in"):
            result = self.observe(dict(h, units=unit), c)
            self.assertEqual(result["units"],unit)
            self.assertEqual(result["body_count"],0)
        self.assertIsNone(self.observe(h,c)["units"])
        self.assertNotIn("body_count",self.observe(h,dict(c,work_part_tag="9")))
        self.assertNotIn("body_count",self.observe(h,c,dict(h,work_part_tag="9")))
        self.assertNotIn("body_count",self.observe(h,dict(c,body_count=True)))
        self.assertEqual(self.observe(dict(h, work_part=False),c)["next_action"],"open_test_part")
        del c["work_part_tag"]
        self.assertNotIn("body_count",self.observe(h,c))


if __name__ == "__main__":
    unittest.main()
