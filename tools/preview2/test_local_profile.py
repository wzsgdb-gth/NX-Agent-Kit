"""Offline Preview 02.2 profile lifecycle. No NX processes or real grants."""
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import local_profile as lp


class LocalProfile(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        base = Path(folder.name).resolve()
        self.store = base / "profiles"
        self.active = self.store / "active.json"
        self.a, self.b = base / "NX 旧版", base / "NX 新版"
        self.versions = {self.a: "1872.1500", self.b: "2206.1000"}
        for root, version in self.versions.items():
            binary = root / "NXBIN"
            (binary / "managed").mkdir(parents=True)
            for name in ("ugraf.exe", "run_journal.exe", "managed/NXOpen.dll",
                         "managed/NXOpen.Utilities.dll"):
                (binary / name).write_bytes(version.encode())
        self.detect = self.enterContext(patch.object(lp.probe, "detect", side_effect=self.discover))
        self.diag = self.enterContext(patch.object(lp.diag, "diagnose", side_effect=self.inspect))
        self.enterContext(patch("subprocess.run", side_effect=AssertionError("must stay offline")))
        self.enterContext(patch("subprocess.Popen", side_effect=AssertionError("must stay offline")))

    def discover(self, root=None, *, separate=False):
        self.assertTrue(separate)
        root = Path(root) if root else self.a
        if root not in self.versions:
            return None, None, "provide_install_root"
        row = dict(root=str(root), executable=str(root / "NXBIN/ugraf.exe"),
                   product_version=self.versions[root])
        return row, 9021, None

    def inspect(self, row, pid, conflict=None):
        return dict(root=row["root"], version=row["product_version"],
                    foreground=dict(connected=False, work_part=None, units=None,
                                    bodies_api="not_checked", units_api="not_checked",
                                    read_grant="unconfirmed", next_action="check_read_only_grant"),
                    background=dict(runner_present=True, license="unverified", execution="not_run",
                                    next_action="verify_background_separately"),
                    documentation={"Part.Bodies":"unknown", "BasePart.PartUnits":"unknown"})

    def prepare(self, root):
        rev = lp.prepare(self.store, root)["revision"]
        self.assertRegex(rev, r"^[a-f0-9]{64}$")
        self.assertTrue((self.store / (rev + ".json")).is_file())
        return rev

    def enable(self, root):
        rev = self.prepare(root)
        lp.activate(self.store, rev)
        self.assertEqual(lp.current(self.store)["revision"], rev)
        return rev

    def test_candidate_does_not_select(self):
        rev = self.prepare(None)
        self.assertFalse(self.active.exists())
        lp.activate(self.store, rev)
        before = self.active.read_bytes()
        self.prepare(self.b)
        self.assertEqual(self.active.read_bytes(), before)

    def test_recheck_without_grant(self):
        rev = self.enable(self.a)
        self.detect.reset_mock()
        self.diag.reset_mock()
        self.assertEqual(lp.current(self.store)["revision"], rev)
        self.assertTrue(self.detect.called)
        self.assertTrue(self.diag.called)
        self.assertEqual(Path(self.diag.call_args.args[0]["root"]), self.a)
        saved = json.loads((self.store / (rev + ".json")).read_bytes())
        self.assertNotIn("9021", [str(v) for v in saved.values()])
        self.assertNotIn("confirmed", saved.values())

    def test_in_place_upgrade_invalidates_profile(self):
        rev = self.enable(self.a)
        marker = self.active.read_bytes()
        ref = self.a / "NXBIN/managed/NXOpen.dll"
        original = ref.read_bytes()
        ref.write_bytes(b"X" * len(original))
        with self.assertRaises(ValueError):
            lp.current(self.store)
        with self.assertRaises(ValueError):
            lp.activate(self.store, rev)
        self.assertEqual(self.active.read_bytes(), marker)
        self.assertNotEqual(self.prepare(self.a), rev)
        ref.write_bytes(original)
        self.assertEqual(lp.current(self.store)["revision"], rev)

    def test_selection_without_read_authorization(self):
        rev = self.enable(self.a)
        result = lp.current(self.store)
        self.assertFalse(result["live_part_read_verified"])
        self.assertFalse(result["write_allowed"])
        self.assertEqual(result["revision"], rev)

    def test_recover_when_current_stale(self):
        first = self.enable(self.a)
        self.enable(self.b)
        (self.b / "NXBIN/run_journal.exe").unlink()
        with self.assertRaises(ValueError):
            lp.current(self.store)
        self.assertEqual(lp.rollback(self.store)["revision"], first)

    def test_conflict_is_not_live_readiness(self):
        self.enable(self.a)
        self.detect.side_effect = None
        self.detect.return_value = (self.discover(self.a, separate=True)[0], None, "select_session")
        result = lp.current(self.store)
        self.assertFalse(result["live_part_read_verified"])
        self.assertEqual(self.diag.call_args.args[2], "select_session")

    def test_exclusive_switch(self):
        rev = self.prepare(self.a)
        with lp.exclusive(self.store):
            with self.assertRaisesRegex(ValueError, "store_busy"):
                lp.activate(self.store, rev)
            self.assertFalse(self.active.exists())

    def test_build_number_change(self):
        self.enable(self.a)
        self.versions[self.a] = "1872.1501"
        with self.assertRaises(ValueError):
            lp.current(self.store)

    def test_idempotent_activation_preserves_previous_installation(self):
        first = self.enable(self.a)
        second = self.enable(self.b)
        self.assertNotEqual(first, second)
        lp.activate(self.store, second)
        lp.rollback(self.store)
        self.assertEqual(lp.current(self.store)["revision"], first)

    def test_refuse_stale_rollback(self):
        self.enable(self.a)
        second = self.enable(self.b)
        marker = self.active.read_bytes()
        (self.a / "NXBIN/ugraf.exe").write_bytes(b"changed")
        with self.assertRaises(ValueError):
            lp.rollback(self.store)
        self.assertEqual(self.active.read_bytes(), marker)
        self.assertEqual(lp.current(self.store)["revision"], second)

    def test_tamper_blocks_activation_and_use(self):
        rev = self.enable(self.a)
        path = self.store / (rev + ".json")
        value = json.loads(path.read_bytes())
        value["write_allowed"] = True
        path.write_text(json.dumps(value), encoding="utf8")
        with self.assertRaises(ValueError):
            lp.current(self.store)
        with self.assertRaises(ValueError):
            lp.activate(self.store, rev)

    def test_unknown_and_invalid_revision(self):
        for bad in ("../active", "f" * 64, "abc"):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                lp.activate(self.store, bad)
        self.assertFalse(self.active.exists())


if __name__ == "__main__":
    unittest.main()
