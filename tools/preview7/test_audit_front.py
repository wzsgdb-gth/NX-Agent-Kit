"""Synthetic historical logs only. No actual home, NX or bridge required."""
from contextlib import redirect_stdout
from io import StringIO
import json
import math
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

if __package__:
    from . import audit_front as tool
else:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import audit_front as tool


class Historical(unittest.TestCase):
    def setUp(self):
        self.folder = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.receipts = self.folder / "receipts"
        self.receipts.mkdir()
        self.early = self.folder / "steps.log"
        self.log = self.folder / "approval_DE.log"
        self.early.write_text("\n".join([json.dumps(self.step(1)), "Traceback private",
                                          json.dumps(self.step(2)), json.dumps(self.step(3))]))
        self.rows = [self.step(i) for i in range(4, 10)]
        self.save()
        self.bridge = self.folder / "de-bridge.json"
        final = self.rows[-1][2]["bodies"][0]
        body = dict(tag=final["id"], bbox_mm=final["bounds_mm"], volume_mm3=final["volume_mm3"],
                    edges=[dict(tag=str(i), type="Circular") for i in range(1, 13)])
        self.bridge.write_text(json.dumps(dict(a=dict(ok=True, units="Millimeters", path="private"),
                                               geo=dict(ok=True, count=1, bodies=[body]))))
        self.resident = self.folder / "de-resident.json"
        self.resident.write_text(json.dumps(dict(result=dict(connected=True, work_part=True,
                                                             body_count=1, feature_count=9))))

    def step(self, i):
        key = str(i)*32
        task = dict(state="pending_manual_review", operation="production" if i <= 5 else "solid",
                    model_modified=False, journal="task_journal.py", task_id=key)
        reply = dict(state="cancelled" if i < 3 else "completed")
        (self.receipts / (key+".json")).write_text(json.dumps(reply))
        if i < 3:
            return [task, reply, {"bodies": []}]
        if i < 5:
            body = dict(id="7", bounds_mm=[0,-10,-10,30,10,10], area_mm2=640*math.pi,
                        volume_mm3=1720*math.pi, face_count=5, edge_count=4)
        else:
            n = i-5
            body = dict(id="8", bounds_mm=[-40,-40,0,40,40,10], area_mm2=(3850+48*n)*math.pi,
                        volume_mm3=(13750-160*n)*math.pi, face_count=4+n, edge_count=4+2*n)
        return [task, reply, dict(part_id="3" if i < 5 else "4", snapshot=str(i)*64, bodies=[body])]

    def save(self):
        lines = [json.dumps(row) for row in self.rows]
        lines.insert(1, "Undo verified 0 0")
        self.log.write_text("\n".join(lines + ["Flange verified"]))

    def reject(self):
        with self.assertRaisesRegex(ValueError, "^invalid historical evidence$"):
            tool.audit(self.folder, self.receipts)

    def test_redacted_partial_only(self):
        result = tool.audit(self.folder, self.receipts)
        self.assertEqual(result["status"], "historical_partial")
        self.assertFalse(result["current_acceptance_verified"])
        self.assertEqual(result["early_tracebacks"], 1)
        self.assertEqual(result["matched_receipts"], 9)
        self.assertEqual(len(result["E"]["step_volumes_mm3"]), 5)
        for private in ("private", "9"*32, "snapshot"+":", str(self.folder)):
            self.assertNotIn(private, json.dumps(result))

    def test_wrong_or_missing_receipt(self):
        path = self.receipts / ("1"*32 + ".json")
        for text in ('{"state":"completed"}', '{"state":"cancelled","state":"cancelled"}'):
            path.write_text(text)
            self.reject()
        path.unlink()
        self.reject()

    def test_bad_undo_and_missing_step(self):
        self.log.write_text(self.log.read_text().replace("Undo verified 0 0", "Undo verified 1 1"))
        self.reject()
        del self.rows[2]
        self.save()
        self.reject()

    def test_bad_readings(self):
        body = self.rows[3][2]["bodies"][0]
        for field, value in (("face_count", 1), ("edge_count", 1), ("volume_mm3", math.nan),
                             ("area_mm2", 1), ("bounds_mm", [-40,-40,False,40,40,10]),
                             ("volume_mm3", 42191.6), ("id", "19")):
            with patch.dict(body, {field: value}):
                self.save()
                self.reject()

    def test_repeated_snapshot_or_task(self):
        self.rows[3][2]["snapshot"] = self.rows[2][2]["snapshot"]
        self.save()
        self.reject()
        self.rows[3] = self.step(7)
        self.rows[3][0]["task_id"] = self.rows[2][0]["task_id"]
        self.save()
        self.reject()

    def test_rejection_with_body(self):
        self.early.write_text(self.early.read_text().replace('"bodies": []', '"bodies": [{}]'))
        self.reject()

    def test_mismatched_bridge(self):
        self.bridge.write_text(self.bridge.read_text().replace("Millimeters", "Inches"))
        self.reject()

    def test_cli_error_redacted(self):
        self.resident.unlink()
        stdout = StringIO()
        args = ["audit_front", "--source", str(self.folder), "--receipts", str(self.receipts)]
        with patch.object(sys, "argv", args), redirect_stdout(stdout):
            self.assertEqual(tool.main(), 2)
        self.assertEqual(json.loads(stdout.getvalue()),
                         dict(status="evidence_rejected", current_acceptance_verified=False))


if __name__ == "__main__":
    unittest.main()
