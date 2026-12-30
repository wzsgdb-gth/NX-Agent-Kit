"""Preview 02.3 repair checks using two simulated local NX installations."""
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import local_profile as lp
import repair
import test_local_profile as fixtures


class Repair(unittest.TestCase):
    def setUp(self):
        # Reuse the isolated installs and discovery stubs without inheriting tests.
        self.fx = fixtures.LocalProfile()
        self.addCleanup(self.fx.doCleanups)
        self.fx.setUp()
        self.store = self.fx.store
        self.a, self.b = self.fx.a, self.fx.b
        self.enable = self.fx.enable
        self.enterContext(patch.object(lp.diag, "background_probe",
                                       side_effect=AssertionError("no background jobs")))
        self.enterContext(patch.object(lp.probe, "build",
                                       side_effect=AssertionError("no bridge compilation")))

    def snapshot(self):
        return {p.name: p.read_bytes() for p in self.store.iterdir() if p.is_file()}

    def proposal(self, expected):
        before = self.snapshot()
        result = repair.plan(self.store)
        self.assertEqual(result["action"], expected)
        self.assertEqual(self.snapshot(), before, "planning must not modify profiles")
        if expected in ("rollback", "rebuild"):
            self.assertTrue(result["token"])
            return result["token"]

    def reject(self, token):
        before = self.snapshot()
        with self.assertRaises(ValueError):
            repair.apply(self.store, token)
        self.assertEqual(self.snapshot(), before)

    def check_switch(self, token, previous):
        result = repair.apply(self.store, token)
        current = lp.current(self.store)
        self.assertEqual(result["revision"], current["revision"])
        self.assertEqual(current["previous"], previous)
        self.assertFalse(current["live_part_read_verified"])
        self.assertFalse(current["write_allowed"])
        self.proposal("healthy")
        self.reject(token)  # The old plan cannot be replayed after selection.
        return result["revision"]

    def test_unconfirmed_grant_does_not_invalidate_profile(self):
        self.enable(self.a)
        self.enable(self.b)
        self.proposal("healthy")
        self.proposal("healthy")
        self.assertFalse(lp.current(self.store)["live_part_read_verified"])

    def test_rollback_to_verified_previous(self):
        first = self.enable(self.a)
        second = self.enable(self.b)
        self.fx.versions[self.b] = "2206.1001"
        token = self.proposal("rollback")
        self.assertEqual(self.check_switch(token, second), first)

    def test_rebuild_preserves_original(self):
        old = self.enable(self.a)
        original = self.store / (old + ".json")
        raw = original.read_bytes()
        self.fx.versions[self.a] = "1872.1501"
        token = self.proposal("rebuild")
        self.assertNotEqual(self.check_switch(token, old), old)
        self.assertEqual(original.read_bytes(), raw)
        self.assertEqual(lp.current(self.store)["diagnostic"]["version"], "1872.1501")

    def test_rebuild_with_in_place_assembly_update(self):
        old = self.enable(self.a)
        target = self.a / "NXBIN/managed/NXOpen.dll"
        target.write_bytes(b"new assembly")
        token = self.proposal("rebuild")
        self.assertNotEqual(self.check_switch(token, old), old)
        self.assertEqual(target.read_bytes(), b"new assembly")

    def test_decline_second_change_after_planning(self):
        self.enable(self.a)
        self.fx.versions[self.a] = "1872.1501"
        token = self.proposal("rebuild")
        self.fx.versions[self.a] = "1872.1502"
        self.reject(token)

    def test_decline_changed_selection_after_planning(self):
        self.enable(self.a)
        self.fx.versions[self.a] = "1872.1501"
        token = self.proposal("rebuild")
        current = self.enable(self.b)
        self.reject(token)
        self.assertEqual(lp.current(self.store)["revision"], current)

    def test_decline_invalidated_previous_after_planning(self):
        self.enable(self.a)
        self.enable(self.b)
        self.fx.versions[self.b] = "2206.1001"
        token = self.proposal("rollback")
        (self.a / "NXBIN/ugraf.exe").write_bytes(b"changed")
        self.reject(token)

    def test_corrupt_selection_needs_manual_review(self):
        self.enable(self.a)
        self.fx.active.write_bytes(b"{")
        self.proposal("manual")

    def test_corrupt_candidate_needs_manual_review(self):
        rev = self.enable(self.a)
        (self.store / (rev + ".json")).write_bytes(b"{}")
        self.proposal("manual")

    def test_invalid_token_does_not_change_files(self):
        self.enable(self.a)
        self.fx.versions[self.a] = "1872.1501"
        self.proposal("rebuild")
        self.reject("0" * 64)


if __name__ == "__main__":
    unittest.main()
