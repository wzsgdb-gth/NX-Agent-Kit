"""Exercise the bridge workflow without NX or a real compiler."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

import bridge_check as api
from test_stamped import StampedBuild  # include compiler-contract cases in the gate


class Workflow(TestCase):
    def setUp(self):
        base = Path(self.enterContext(TemporaryDirectory())).resolve()
        self.root = base / "NX"
        self.out = base / "work"
        for name in ("NXBIN", "UGII"):
            exe = self.root / name / "ugraf.exe"
            exe.parent.mkdir(parents=True)
            exe.write_bytes(b"test")
        self.row = dict(root=str(self.root), fingerprint="abc", version="1872")
        self.enterContext(patch.object(api.local, "choose", return_value=self.row))
        self.proc = dict(pid=5, started="100")
        self.bound = dict(self.proc, executable=str(self.root / "NXBIN/ugraf.exe"))
        self.select = self.enterContext(patch.object(api.target, "select", side_effect=self.select_target))
        self.grants = self.enterContext(patch.object(api.session, "discover",
                                                     return_value=dict(partial=False, candidates=[])))
        self.check = self.enterContext(patch.object(api.lifecycle, "check", return_value=dict(ok=True)))
        self.enterContext(patch.object(api.compiler, "inputs", return_value=[self.root / "NXBIN/ugraf.exe"]))
        self.enterContext(patch.object(api.compiler, "build", side_effect=self.build))
        self.identity = self.enterContext(patch.object(api.build_key, "identity", return_value="ab"*32))
        self.key = "a"*32

    def select_target(self, row, pid, *, with_executable=False):
        return self.bound if with_executable else self.proc

    def build(self, row, folder, *, stamped):
        self.assertTrue(stamped)
        self.assertEqual(Path(row["executable"]), self.root / "NXBIN/ugraf.exe")
        prefix = api.compiler.snapshot([self.root / "NXBIN/ugraf.exe"])[:8]
        sub = folder / ("ro-" + prefix + "-abcd")
        sub.mkdir()
        dll = sub / ("NxakReadOnly_" + self.key + ".dll")
        dll.write_bytes(b"dll")
        record = dict(build_id=self.key, root=str(self.root), version="1872", measure=False,
                      inputs=api.compiler.snapshot([self.root / "NXBIN/ugraf.exe"]),
                      dll_sha256=api.compiler.digest(dll))
        (sub / "build.json").write_text(json.dumps(record))
        return dict(record, dll=str(dll))

    def invoke(self, action="prepare"):
        return api.run(action, self.root, self.out)

    def test_end_to_end(self):
        self.assertEqual(self.invoke()["next_action"], "load_in_nx_and_confirm")
        self.assertEqual(self.invoke("review")["status"], "candidate_matches")
        self.check.assert_not_called()
        for op in api.LIVE:
            self.assertEqual(self.invoke(op)["status"], "observed")
            self.check.assert_called_with(self.root, 5, op, build_id=self.key)

    def test_build_without_session(self):
        self.select.side_effect = None
        self.select.return_value = None
        self.assertEqual(self.invoke()["next_action"], "start_matching_nx")
        with self.assertRaises(api.Halt):
            self.invoke("check")
        self.check.assert_not_called()

    def test_existing_grant(self):
        self.grants.return_value["candidates"].append(dict(pid_hint=5))
        self.assertEqual(self.invoke()["next_action"], "check_existing_bridge")
        self.grants.return_value["partial"] = True
        with self.assertRaises(api.Halt):
            self.invoke("review")

    def test_changed_installation(self):
        self.invoke()
        self.row["fingerprint"] = "changed"
        with self.assertRaises(api.Halt):
            self.invoke("release")
        self.check.assert_not_called()

    def test_modified_dll(self):
        Path(self.invoke()["dll"]).write_bytes(b"changed")
        with self.assertRaises(api.Halt):
            self.invoke("check")
        self.check.assert_not_called()

    def test_duplicate_or_redirected_record(self):
        self.invoke()
        path = self.out / "candidate.json"
        data = json.loads(path.read_bytes())
        for raw in (json.dumps(dict(data, directory="..")), '{"directory":"x","directory":"y"}'):
            path.write_text(raw)
            with self.assertRaises(api.Halt):
                self.invoke("release")
        self.check.assert_not_called()

    def test_pid_reused(self):
        self.invoke()
        self.select.side_effect = [self.bound, dict(pid=5, started="101")]
        with self.assertRaisesRegex(api.Halt, "rescan_process"):
            self.invoke("release")
        self.check.assert_not_called()

    def test_postcheck_failed_no_replay(self):
        self.invoke()
        self.select.side_effect = [self.bound, self.proc, None]
        with self.assertRaisesRegex(api.Halt, "do_not_replay"):
            self.invoke("release")
        self.check.assert_called_once()

    def test_no_overwrite(self):
        self.invoke()
        with self.assertRaises(ValueError):
            self.invoke()
