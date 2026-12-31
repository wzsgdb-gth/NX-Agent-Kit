"""Offline policy tests. Mocks never produce receipts or contact applications."""
from contextlib import redirect_stdout
import hashlib
import io
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from unittest import TestCase, main
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import assess_cutover as gate


class Policy(TestCase):
    def setUp(self):
        self.base = Path(self.enterContext(TemporaryDirectory())).resolve()

    def test_missing_folder_stays_closed_and_prints_no_paths(self):
        dest = self.base / "private-client-location"
        buf = io.StringIO()
        with redirect_stdout(buf):
            self.assertEqual(gate.main(["--evidence", str(dest)]), 3)
        self.assertNotIn(str(dest), buf.getvalue())
        report = json.loads(buf.getvalue())
        self.assertIs(report["cutover_allowed"], False)
        self.assertEqual(report["decision"], "invalid_evidence")
        self.assertEqual(len(report["missing_or_invalid"]), 8)
        self.assertFalse(dest.exists())

    def test_even_complete_history_cannot_approve(self):
        with patch.multiple(gate, package=lambda p: "test", offline=lambda p: {},
                            setup=lambda p: {}, migration=lambda p: {},
                            bridges=lambda p, n: {}, background=lambda p, n: {"prt_sha256": n}):
            buf = io.StringIO()
            with redirect_stdout(buf):
                self.assertEqual(gate.main(["--evidence", str(self.base)]), 2)
            report = json.loads(buf.getvalue())
        self.assertEqual(report["scope"], "historical_only")
        self.assertEqual(report["baseline"], "07.59.1")
        self.assertEqual(report["missing_or_invalid"], [])
        self.assertEqual(report["decision"], "live_review_required")
        self.assertIs(report["production_ready"], False)
        self.assertIs(report["cutover_allowed"], False)
        self.assertIn("actual_client_load_tasks_rollback", report["additional_evidence_needed"])

    def test_duplicate_step_run_is_rejected(self):
        with patch.object(gate, "background", return_value={"prt_sha256": "duplicate"}):
            report = gate.assess(self.base)
        self.assertIn("distinct_background_runs", report["missing_or_invalid"])

    def test_migration_is_only_a_copy(self):
        sample = dict(existing_copy=47, alternate_synthetic=47, mismatched_root_rejected=True,
                      rollback_byte_exact=True, client_changed=False, cutover_allowed=False)
        with patch.object(gate, "read", return_value=json.dumps(sample).encode()):
            self.assertIs(gate.migration(self.base)["actual_client_verified"], False)
        for key, value in (("client_changed", True), ("existing_copy", 46),
                           ("mismatched_root_rejected", 1), ("rollback_byte_exact", False),
                           ("cutover_allowed", True), ("alternate_synthetic", 47.0)):
            with self.subTest(key=key), patch.object(gate, "read", return_value=json.dumps(
                    {**sample, key: value}).encode()), self.assertRaises(ValueError):
                gate.migration(self.base)

    def test_compilation_log_does_not_supply_live_evidence(self):
        rows = [json.dumps(dict(version=v, loaded=True)) for v in gate.BUILDS.values()]
        with patch.object(gate, "read", return_value="\n".join(rows).encode()), self.assertRaises(ValueError):
            gate.bridges(self.base, "NX1872")

    def test_untrusted_receipts(self):
        for bad in (b'{"loaded":true,"loaded":false}', b'{"n":NaN}', b'{"n":1e900}', b'[]'):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                gate.decode(bad)

    def test_archive_must_match_reference_not_only_sidecar(self):
        data = b"wrong zip"
        (self.base / gate.ZIP).write_bytes(data)
        (self.base / (gate.ZIP + ".sha256")).write_bytes(
            (hashlib.sha256(data).hexdigest() + "  " + gate.ZIP).encode())
        with self.assertRaises(ValueError):
            gate.package(self.base)

    def test_geometry_requires_real_dimensions(self):
        sample = dict(face_count=6, edge_count=12, volume_mm3=1200, area_mm2=800,
                      bounds_mm=[0, 0, 0, 20, 12, 5])
        gate.geometry(sample)
        for key, value in (("volume_mm3", 1199), ("face_count", 7),
                           ("bounds_mm", [False, 0, 0, 20, 12, 5]), ("bounds_mm", [0, 0])):
            with self.subTest(key=key), self.assertRaises(ValueError):
                gate.geometry({**sample, key: value})
        with self.assertRaises(KeyError):
            gate.geometry(sample, step=True)


if __name__ == "__main__":
    main()
