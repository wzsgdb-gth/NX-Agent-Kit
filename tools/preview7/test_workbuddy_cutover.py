"""Exercise the cloned WorkBuddy transaction without a live account or UG."""
import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import workbuddy_cutover as cut


class Cutover(unittest.TestCase):
    def setUp(self):
        self.base = Path(self.enterContext(TemporaryDirectory())).resolve()
        self.package = self.base / "install"
        python = cut.executable(self.package)
        python.parent.mkdir(parents=True)
        python.touch()
        (python.parents[1] / ".nxak-managed-v2").write_bytes(b"NXAK2")
        for name in cut.wb.TARGETS.values():
            (self.package / "v2" / name).touch()
        self.root = self.base / "NX1872"
        self.root.mkdir()
        self.folder = self.base / "transaction"
        self.target = self.folder / cut.ACTIVE
        self.services = {"other": {"env": {"PRIVATE": "sentinel"}}}
        for name, module in (("nx_api", "src/api_service.py"), ("nx_runtime", "agent.py")):
            args = ["-B", str(self.base / module)]
            if name == "nx_runtime":
                args.append("serve")
            self.services[name] = dict(command=str(python), args=args,
                                       env={"UGII_BASE_DIR": str(self.root), "private": "legacy"})
        self.raw = b"\xef\xbb\xbf" + json.dumps({"mcpServers": self.services}, indent=3).encode() + b"\r\n"

    def prepare(self):
        self.pin = cut.prepare(self.folder, self.raw, self.package, self.root)

    def switch(self):
        return cut.transition(self.folder, self.pin, "switch")

    def rollback(self):
        return cut.transition(self.folder, self.pin, "rollback")

    def test_cross_process_round_trip(self):
        self.prepare()
        summary = cut.invoke("switch", self.folder, self.pin)
        self.assertTrue(summary["verified"])
        self.assertNotIn("sentinel", str(summary))
        observed = cut.wb.decode(self.target.read_bytes())["mcpServers"]
        self.assertEqual(observed["other"], self.services["other"])
        self.assertTrue(all(not observed[name]["env"] for name in cut.wb.TARGETS))
        cut.invoke("switch", self.folder, self.pin, reject=True)
        self.assertTrue(cut.invoke("rollback", self.folder, self.pin)["changed"])
        self.assertFalse(self.rollback()["changed"])
        self.assertEqual(self.target.read_bytes(), self.raw)

    def test_no_reuse_or_wrong_pin(self):
        self.prepare()
        with self.assertRaises(FileExistsError):
            self.prepare()
        with self.assertRaises(ValueError):
            cut.transition(self.folder, "bad", "switch")
        self.assertEqual(self.target.read_bytes(), self.raw)

    def test_reject_duplicate_service(self):
        self.services["NX_API"] = self.services["nx_api"]
        self.raw = cut.encode({"mcpServers": self.services})
        with self.assertRaises(ValueError):
            self.prepare()
        self.assertFalse(self.folder.exists())

    def test_config_changed_before_switch(self):
        self.prepare()
        self.target.write_bytes(self.raw + b" ")
        with self.assertRaises(ValueError):
            self.switch()
        self.assertEqual(self.target.read_bytes(), self.raw + b" ")

    def test_other_edits_preserved_on_conflict(self):
        self.prepare()
        self.switch()
        changed = cut.wb.decode(self.target.read_bytes())
        changed["mcpServers"]["other"] = {"new": True}
        self.target.write_bytes(cut.encode(changed))
        with self.assertRaises(ValueError):
            self.rollback()
        self.assertEqual(cut.wb.decode(self.target.read_bytes()), changed)

    def test_tampered_stage_file_or_manifest(self):
        self.prepare()
        for name in (cut.NEXT, cut.MANIFEST):
            path = self.folder / name
            data = path.read_bytes()
            path.write_bytes(data + b" ")
            with self.assertRaises(ValueError):
                self.switch()
            self.assertEqual(self.target.read_bytes(), self.raw)
            path.write_bytes(data)

    def test_backup_corruption_does_not_replace_active(self):
        self.prepare()
        self.switch()
        active = self.target.read_bytes()
        (self.folder / cut.BACKUP).write_bytes(b"bad")
        with self.assertRaises(ValueError):
            self.rollback()
        self.assertEqual(self.target.read_bytes(), active)

    def test_rollback_with_missing_v2_payload(self):
        self.prepare()
        self.switch()
        (self.folder / cut.NEXT).unlink()
        cut.executable(self.package).unlink()
        self.assertTrue(self.rollback()["changed"])
        self.assertEqual(self.target.read_bytes(), self.raw)

    def test_failed_replace_does_not_damage_backup_or_profile(self):
        self.prepare()
        self.switch()
        active = self.target.read_bytes()
        before = set(self.folder.iterdir())
        with patch.object(os, "replace", side_effect=PermissionError), self.assertRaises(PermissionError):
            self.rollback()
        self.assertEqual(set(self.folder.iterdir()), before)
        self.assertEqual(self.target.read_bytes(), active)
        self.assertTrue(self.rollback()["verified"])

    def test_no_lock_stealing(self):
        self.prepare()
        lock = self.folder / "exclusive.lock"
        lock.touch()
        with self.assertRaises(FileExistsError):
            self.switch()
        self.assertTrue(lock.exists())
        self.assertEqual(self.target.read_bytes(), self.raw)

    def test_link_to_external_file_rejected(self):
        self.prepare()
        external = self.base / "private.bin"
        os.link(self.target, external)
        with self.assertRaises(ValueError):
            self.switch()
        self.assertEqual(external.read_bytes(), self.raw)


if __name__ == "__main__":
    unittest.main()
