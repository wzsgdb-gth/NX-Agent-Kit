import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import bridge_probe as probe


class Probe(unittest.TestCase):
    def test_selection(self):
        row = {"executable": "A"}
        self.assertIsNone(probe.select([row, row], []))
        self.assertIsNone(probe.select([row], [{"path": "B"}]))
        self.assertIsNone(probe.select([row], [{"path": "A"}] * 2))
        self.assertIs(probe.select([row], [{"path": "A"}]), row)

    def test_no_process(self):
        with patch.object(probe.session, "discover") as find:
            self.assertEqual(probe.status(".", None)["next_action"], "start_matching_nx")
            find.assert_not_called()

    def test_grant(self):
        row = {"profile": "fixture", "protocol": 2, "pid_hint": 30}
        with patch.object(probe.session, "discover") as find, patch.object(probe.session, "Session") as client:
            for rows, partial in [([], False), ([row, row], False), ([row], True),
                                  ([dict(row, protocol=1)], False), ([dict(row, pid_hint=29)], False)]:
                find.return_value = {"partial": partial, "candidates": rows}
                self.assertFalse(probe.status(".", 30).get("connected"))
            client.assert_not_called()
            find.return_value = {"partial": False, "candidates": [row]}
            ask = client.return_value.ask
            result = {"connected": True, "session_pid": 31, "work_part": False}
            ask.return_value = {"result": result}
            self.assertFalse(probe.status(".", 30).get("connected"))
            result["session_pid"] = 30
            self.assertTrue(probe.status(".", 30)["connected"])
            self.assertTrue(all(c.args == ("nx_status",) for c in ask.call_args_list))

    def test_update_in_place(self):
        with tempfile.TemporaryDirectory() as folder:
            dll = Path(folder) / "NxakReadOnly.dll"
            dll.write_bytes(b"fixture")
            dep = dll.with_name("NXOpen.dll")
            dep.write_bytes(b"1")
            row = {"root": folder, "product_version": "1"}
            saved = {"root": folder, "version": "1", "inputs": probe.snapshot([dep]),
                     "dll_sha256": probe.digest(dll)}
            dll.with_name("build.json").write_text(json.dumps(saved), encoding="utf8")
            with patch.object(probe, "detect", return_value=(row, None, None)),                     patch.object(probe, "inputs", return_value=[dep]),                     patch.object(sys, "argv", ["probe", "verify", "--dll", str(dll)]):
                self.assertEqual(probe.main()["next_action"], "candidate_matches")
                dep.write_bytes(b"2")
                self.assertEqual(probe.main()["next_action"], "rebuild_required")
                dep.write_bytes(b"1")
                dll.write_bytes(b"changed")
                self.assertEqual(probe.main()["next_action"], "rebuild_required")


if __name__ == "__main__":
    unittest.main()
