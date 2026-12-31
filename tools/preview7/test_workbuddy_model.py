"""No WorkBuddy, client settings or NX process is used by these fixtures."""
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import workbuddy_model as model


class WorkBuddyModel(unittest.TestCase):
    def setUp(self):
        self.out = Path(self.enterContext(TemporaryDirectory())).resolve()
        self.run_id = "a" * 32
        model.write(self.out / "run", self.run_id.encode("ascii"))
        model.write(self.out / "mcp.json", model.config(self.run_id))
        self.ancestor = self.enterContext(patch.object(model.project, "workbuddy_parent", return_value=True))
        self.enterContext(patch.object(model, "validate_install"))
        self.fake = self.enterContext(patch.object(model, "cycle", side_effect=self.synthetic))

    def synthetic(self, folder):
        body = dict(volume_mm3=1200, area_mm2=800, bounds_mm=[0, 0, 0, 20, 12, 5],
                    face_count=6, edge_count=12)
        result = dict(before_save=body.copy(), after_reopen=body.copy(), file_session=True,
                      operations=model.evidence.STEPS.copy(), empty_after_close=True,
                      step_solid_records=1, verified_session_receipts=9, mcp_status_pairs=9,
                      foreground_tickets_used=0)
        for ext in ("step", "prt"):
            data = ext.encode("ascii")
            model.write(folder / ("cycle." + ext), data)
            result[ext + "_bytes"] = len(data)
            result[ext + "_sha256"] = model.digest(data)
        return result

    def invoke(self):
        return model.execute(self.out, self.run_id)

    def test_no_other_services_or_external_model_arguments(self):
        services = json.loads(model.config(self.run_id))["mcpServers"]
        self.assertEqual(list(services), ["nxak761_model"])
        self.assertEqual(services[model.SERVICE]["args"],
                         ["-I", "-B", str(model.HERE), "host", "--run", self.run_id])
        self.assertFalse(model.status(self.out)["verified"])

    def test_wrong_client_or_stale_run(self):
        self.ancestor.return_value = False
        with self.assertRaises(ValueError):
            self.invoke()
        self.ancestor.return_value = True
        with self.assertRaises(ValueError):
            model.execute(self.out, "b" * 32)
        self.assertFalse(model.status(self.out)["claimed"])
        self.fake.assert_not_called()

    def test_retired_host_cannot_start_job(self):
        model.write(self.out / "retired", b"retired")
        with self.assertRaises(ValueError):
            self.invoke()
        self.fake.assert_not_called()

    def test_exclusive_admission(self):
        def try_once(_):
            try:
                return self.invoke()["ok"]
            except FileExistsError:
                return False
        with ThreadPoolExecutor(max_workers=4) as executor:
            self.assertEqual(sum(executor.map(try_once, range(4))), 1)
        self.fake.assert_called_once()
        self.assertTrue(model.status(self.out)["verified"])
        self.assertFalse(model.status(self.out)["cutover_allowed"])

    def test_failure_consumes_run(self):
        self.fake.side_effect = RuntimeError("simulated failure")
        with self.assertRaises(RuntimeError):
            self.invoke()
        with self.assertRaises(FileExistsError):
            self.invoke()
        self.fake.assert_called_once()
        self.assertTrue(model.status(self.out)["failed"])
        self.assertFalse(model.status(self.out)["verified"])

    def test_reopened_geometry_required(self):
        def changed(folder):
            result = self.synthetic(folder)
            result["after_reopen"]["volume_mm3"] = 1199
            return result
        self.fake.side_effect = changed
        with self.assertRaises(ValueError):
            self.invoke()
        self.assertFalse(model.status(self.out)["verified"])

    def test_artifact_replaced(self):
        self.invoke()
        (self.out / "cycle.prt").write_bytes(b"PRT")
        with self.assertRaises(ValueError):
            model.status(self.out)

    def test_record_rejected_for_different_run_or_foreground_ticket(self):
        self.invoke()
        path = self.out / "receipt.json"
        original = path.read_bytes()
        altered = json.loads(original)
        altered["run"] = "b" * 32
        path.write_bytes(model.encode(altered))
        with self.assertRaises(ValueError):
            model.status(self.out)
        altered = json.loads(original)
        altered["result"]["foreground_tickets_used"] = 1
        path.write_bytes(model.encode(altered))
        with self.assertRaises(ValueError):
            model.status(self.out)


if __name__ == "__main__":
    unittest.main()
