"""Compare disposable preview and background histories without calling NX."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

import model_review as review
import test_dispatch_receipt as background
from test_preview_history import save_preview


class Review(TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory())).resolve()
        self.enterContext(patch.object(Path, "home", return_value=self.root))
        for target in ("subprocess.Popen", "socket.create_connection", "model.dispatch.dispatch"):
            self.enterContext(patch(target, side_effect=AssertionError("offline only")))
        self.job = self.root / "existing"
        self.key = "a" * 64
        self.raw, self.approval, self.front = save_preview(self.root, "flange", self.key)
        self.source = self.root / "input.json"
        self.source.write_bytes(self.raw)
        background.Receipt.fixture(self)

    def check(self):
        report = review.review(self.source, self.approval, self.key, self.job)
        self.assertFalse(report["nx_started"] or report["retry_allowed"] or report["execution_authorized"])
        self.assertNotIn(self.approval, json.dumps(report))
        self.assertNotIn(self.root.name, json.dumps(report))
        return report

    def test_cross_channel(self):
        report = self.check()
        self.assertEqual(report["status"], "geometry_verified")
        self.assertTrue(report["historical_only"] and report["compared_background"])
        self.assertFalse(report["remeasured"])
        self.assertEqual(report["cylinder_count"], 6)
        self.assertAlmostEqual(report["absolute_difference_mm3"], 0)
        self.assertEqual(report["model_sha256"], review.model.digest(self.raw))

    def test_front_alone_does_not_prove_background(self):
        report = review.review(self.source, self.approval, self.key)
        self.assertEqual(report["status"], "preview_record_verified")
        self.assertFalse(report["compared_background"])
        self.assertNotIn("model_sha256", report)

    def test_mismatched_inputs(self):
        for file in (self.source, self.job / "model.prt", self.job / "request.json",
                     self.job / "saved.json", self.job / "receipt.json"):
            before = file.read_bytes()
            file.write_bytes(before + b"!")
            with self.subTest(file=file):
                self.assertEqual(self.check()["status"], "unverified")
            file.write_bytes(before)
        self.key = "0" * 64
        self.assertEqual(self.check()["status"], "unverified")

    def test_no_fallback_on_missing_background(self):
        self.job = self.root / "missing"
        self.assertEqual(self.check()["status"], "unverified")
        self.assertFalse(self.job.exists())

    def test_change_during_comparison(self):
        compare = review.check_part.compare

        def changed(*args, **kwargs):
            result = compare(*args, **kwargs)
            (self.job / "model.prt").write_bytes(b"changed")
            return result

        with patch.object(review.check_part, "compare", changed):
            self.assertEqual(self.check()["status"], "unverified")

    def test_geometry_difference_is_not_a_pass(self):
        with patch.object(review.check_part, "compare", return_value=dict(status="mismatch")):
            self.assertEqual(self.check()["next_action"], "inspect_geometry_difference")
