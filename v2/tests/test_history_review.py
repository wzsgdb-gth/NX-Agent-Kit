"""Offline historical package matching. No archives, NX processes or network."""
import math
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import background_ready
import history_review
import model


class HistoryReview(unittest.TestCase):
    def setUp(self):
        self.home = Path(self.enterContext(TemporaryDirectory())).resolve()
        self.enterContext(patch.object(Path, "home", return_value=self.home))
        for name in ("subprocess.Popen", "socket.create_connection", "socket.socket.connect"):
            self.enterContext(patch(name, side_effect=AssertionError("offline review only")))
        root = self.home / "NX"
        binaries = root / "NXBIN"
        binaries.mkdir(parents=True)
        for name in ("ugraf.exe", "run_journal.exe"):
            (binaries / name).write_bytes(b"fixture")
        inventory = model.dispatch.compat_inventory
        self.enterContext(patch.object(inventory, "_discover", return_value=[
            dict(root=str(root), product_version="1872.1500", runner_present=True,
                 executable=str(binaries / "ugraf.exe"))]))
        self.row, = inventory.scan([root])
        self.output = self.home / "output"
        self.store = self.home / "store"
        self.store.mkdir()
        self.key = model.digest(b"historical package")
        self.package = self.store / self.key
        self.package.mkdir()
        self.candidates = self.enterContext(patch.object(
            history_review.history_sources, "candidates", return_value=[(self.key, self.package)]))
        self.compatible = self.enterContext(patch.object(
            history_review.history_binding, "compatible", side_effect=self.compatibility))

        raw = model.encode(dict(protocol="nxak.plan/1", request_id="test-shaft", operation="shaft",
                                target=dict(kind="new_part", revision=0), scope="validate", preview=True,
                                units="mm", params=dict(segments=[dict(d=20, l=10), dict(d=12, l=20)])))
        volume = math.pi * 1720

        def launch(selected, folder, digest):
            (folder / "model.prt").write_bytes(b"synthetic")
            model.persist(folder / "saved.json", dict(digest=digest, volume_mm3=volume))
            return volume

        measured = dict(units="mm", solid_count=1, bounds=[0, -10, -10, 30, 10, 10], face_count=5,
                        cylinders=[[0, 0, 20, 0, 10, 1], [0, 0, 12, 10, 30, 1]], volume_mm3=volume)
        approval = model.submit(raw, "create", root, output=self.output)["approval"]
        with patch.object(model.dispatch.build, "launch", launch), patch.object(
                model.dispatch.build, "reopen", return_value=measured):
            self.record = model.submit(raw, "create", root, output=self.output, approval=approval)
        self.assertEqual(self.record["status"], "verified")
        self.claim = model.read(model.location(approval) / "claim.json")
        self.old_code = dict(self.claim["code"], **{"model.py": model.digest(b"older model.py")})
        self.enterContext(patch.object(model, "submit", side_effect=AssertionError("no replay")))

    def compatibility(self, package, code):
        return package == self.package and code == self.old_code

    def historical(self, **changes):
        # Retain valid outer hashes even for a forged claim. Review must independently
        # reconstruct source, routing, installation, parent identity and output path.
        claim = dict(self.claim, code=self.old_code)
        claim.update(changes)
        approval = model.digest(model.encode(claim))
        folder = model.location(approval)
        folder.mkdir()
        model.persist(folder / "claim.json", claim)
        record = dict(self.record, approval=approval)
        if "target" in changes:
            record["dispatch"] = dict(record["dispatch"], fingerprint=claim["target"])
        model.persist(folder / "outcome.json", dict(record=record, sha256=model.digest(model.encode(record))))
        return approval

    def review(self, approval):
        result = history_review.review(self.row, self.output, approval, self.store)
        self.assertIs(result["historical_only"], True)
        for flag in ("retry_allowed", "nx_started", "execution_authorized", "license_checked"):
            self.assertIs(result[flag], False)
        if result["status"] == "unverified":
            self.assertEqual(result["matched_packages"], [])
        return result

    def test_historical_model_digest(self):
        approval = self.historical()
        self.assertEqual(background_ready.review(self.row, self.output, approval)["status"], "unverified")
        self.candidates.return_value.insert(0, ("a"*64, self.store / "unrelated"))
        result = self.review(approval)
        self.assertEqual(result["status"], "historical_verified")
        self.assertEqual(result["matched_packages"], [self.key])
        self.assertEqual(result["operations"], ["shaft"])
        self.candidates.assert_any_call(self.store)
        self.compatible.assert_any_call(self.package, self.old_code)

    def test_approval_disappears_during_review(self):
        self.candidates.side_effect = [[(self.key, self.package)], []]
        self.assertEqual(self.review(self.historical())["status"], "unverified")

    def test_missing_package(self):
        self.candidates.return_value = []
        self.assertEqual(self.review(self.historical())["status"], "unverified")

    def test_unrelated_package(self):
        self.candidates.return_value = [("d"*64, self.store / "other")]
        self.assertEqual(self.review(self.historical())["status"], "unverified")

    def test_forged_other_bindings(self):
        for field, value in (("target", "a"*64), ("request_ids", ["replaced"]),
                             ("source_sha256", "b"*64), ("output", str(self.home / "elsewhere")),
                             ("intent", "preview"), ("engine", "foreground"), ("extra", True)):
            with self.subTest(field=field):
                self.assertEqual(self.review(self.historical(**{field: value}))["status"], "unverified")

    def test_changed_installation(self):
        approval = self.historical()
        (Path(self.row["root"]) / "NXBIN/run_journal.exe").write_bytes(b"new")
        self.assertEqual(self.review(approval)["status"], "unverified")

    def test_missing_outcome_never_repaired(self):
        approval = self.historical()
        outcome = model.location(approval) / "outcome.json"
        outcome.unlink()
        self.assertEqual(self.review(approval)["status"], "incomplete")
        self.assertFalse(outcome.exists())


if __name__ == "__main__":
    unittest.main()
