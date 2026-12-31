import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import matrix


class MatrixTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        base = Path(temp.name).resolve()
        self.root = base / "nx"
        self.store = base / "records"
        self.root.mkdir()
        self.store.mkdir()
        self.row = dict(root=str(self.root), key="a"*64, runner_present=True)
        self.scan = self.enterContext(patch.object(matrix, "inventory", return_value=[self.row]))
        self.dispatch = self.enterContext(patch.object(matrix.dispatch, "dispatch", side_effect=[
            dict(status="prepared", fingerprint="draft"),
            dict(status="verified", receipt=dict(model_sha256="b"*64, request_sha256="c"*64,
                                                 measured=dict(volume_mm3=100.0)))]))
        self.audit = self.enterContext(patch.object(matrix.dispatch.batch_audit, "verify_item"))
        self.host = self.enterContext(patch.object(matrix.compat_host, "run_host", return_value=dict(
            status="rolled_back", compared_front=True, hole_count=4, saved_part=False,
            live_endpoint=False, volume_mm3=100.0)))

    def test_pair_never_authorizes_interactive(self):
        result = matrix.exercise(self.store, self.root)
        self.assertTrue(result["isolated_pair_verified"])
        self.assertFalse(result["write_allowed"])
        self.assertEqual(result["checks"]["interactive"]["status"], "unknown")
        self.assertEqual(self.audit.call_count, 2)
        self.assertEqual(self.dispatch.call_args.kwargs["approval"], "draft")
        other = matrix.report(self.store, dict(self.row, key="d"*64))
        self.assertFalse(other["isolated_pair_verified"])
        matrix.compat_records.record(self.store, self.row["key"], "background", True,
                                     {"job":"other", "model_sha256":"b"*64})
        self.assertFalse(matrix.report(self.store, self.row)["isolated_pair_verified"])

    def test_drift_stops_before_host(self):
        self.scan.side_effect = [[self.row], [dict(self.row, key="d"*64)]]
        with self.assertRaises(ValueError):
            matrix.exercise(self.store, self.root)
        self.host.assert_not_called()
        self.assertEqual(matrix.report(self.store, self.row)["checks"]["background"]["status"], "failed")

    def test_bad_host_keeps_background(self):
        self.host.return_value["saved_part"] = True
        with self.assertRaises(ValueError):
            matrix.exercise(self.store, self.root)
        checks = matrix.report(self.store, self.row)["checks"]
        self.assertEqual(checks["background"]["status"], "passed")
        self.assertEqual(checks["front_host"]["status"], "failed")

    def test_explicit_consent_and_single_installation(self):
        for flags in ([], ["--allow-test"], ["--root", "one"],
                      ["--root", "one", "--root", "two", "--allow-test"]):
            with patch.object(sys, "argv", ["matrix", "test", "--store", str(self.store), *flags]), \
                    patch("sys.stderr"), self.assertRaises(SystemExit):
                matrix.main()
        self.dispatch.assert_not_called()

    def test_read_only_scan(self):
        with patch.object(sys, "argv", ["matrix", "scan", "--store", str(self.store)]), \
                patch("sys.stdout"):
            self.assertEqual(matrix.main(), 0)
        self.assertFalse(list(self.store.iterdir()))
        self.dispatch.assert_not_called()
        self.host.assert_not_called()
