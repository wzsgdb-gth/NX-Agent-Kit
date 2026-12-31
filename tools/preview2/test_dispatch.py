"""Preview 03.6. Verify fingerprints and single-route execution without NX."""
import json
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import dispatch


def encode(value):
    return json.dumps(value, separators=(",", ":")).encode("utf8")


class Dispatch(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name).resolve()
        self.root = self.install("NX 1872")
        self.version = "1872.1500"
        self.discovery = self.enterContext(patch.object(dispatch.compat_inventory, "_discover",
                                                        side_effect=self.discover))
        self.output = self.base / "输出 01"
        self.raw = (HERE / "flange.json").read_bytes()
        item = json.loads(self.raw)
        self.multi = encode(dict(protocol="nxak.batch/1",
                                 items=[item, dict(item, request_id="other")]))
        self.writer = SimpleNamespace(profile="res" + "b"*24)
        self.state = dict(connected=True, work_part=True, writer="p9-v2", preview_only=True, hole_measurement=True,
                          session_pid=7201, work_part_tag="12345", seq=7,
                          locked=False, remaining=143, bodies=0, undo=False)
        self.select = self.enterContext(patch.object(dispatch.route_target, "select_front",
                                                     return_value=(self.writer, self.state)))
        self.front = self.enterContext(patch.object(dispatch.front, "preview"))
        self.single = self.enterContext(patch.object(dispatch.build, "build"))
        self.batch = self.enterContext(patch.object(dispatch.batch, "run"))
        self.engines = (self.front, self.single, self.batch)
        for mock in self.engines:
            mock.return_value = dict(engine="foreground" if mock is self.front else "background",
                                     status="uncertain", retry_allowed=False, error="unconfirmed")
        for name in ("subprocess.run", "subprocess.Popen", "socket.create_connection"):
            self.enterContext(patch(name, side_effect=AssertionError("offline only")))

    def install(self, name):
        root = self.base / name
        (root / "NXBIN").mkdir(parents=True)
        for binary in ("ugraf.exe", "run_journal.exe"):
            (root / "NXBIN" / binary).write_bytes(b"fixture only")
        return root

    def discover(self, roots):
        root, = roots
        return [dict(root=str(root), product_version=self.version,
                     executable=str(root / "NXBIN/ugraf.exe"),
                     runner_present=(root / "NXBIN/run_journal.exe").is_file())]

    def routes(self):
        yield self.raw, "preview", dict(profile=self.writer.profile), self.front
        yield self.raw, "create", dict(output=self.output), self.single
        yield self.multi, "create", dict(output=self.output), self.batch

    def no_execution(self):
        for mock in self.engines:
            mock.assert_not_called()
        self.assertFalse(self.output.exists())

    def prepare(self, raw, intent, **kwargs):
        result = dispatch.dispatch(raw, intent, self.root, **kwargs)
        self.assertEqual(result["status"], "prepared", result)
        self.assertIs(result["retry_allowed"], False)
        self.assertIsInstance(result["fingerprint"], str)
        self.assertTrue(result["fingerprint"])
        self.no_execution()
        return result["fingerprint"]

    def reject(self, raw, intent, root=None, **kwargs):
        result = dispatch.dispatch(raw, intent, root or self.root, **kwargs)
        self.assertEqual(result["status"], "rejected", result)
        self.assertIs(result["retry_allowed"], False)
        self.no_execution()

    def test_no_execution_without_matching_approval(self):
        for raw, intent, kwargs, _ in self.routes():
            token = self.prepare(raw, intent, **kwargs)
            self.assertEqual(token, self.prepare(raw, intent, **kwargs))
            for invalid in ("incorrect", "0"*64, True):
                with self.subTest(intent=intent, invalid=invalid):
                    self.reject(raw, intent, approval=invalid, **kwargs)

    def test_invalid_or_ambiguous_request(self):
        self.reject(self.raw, "auto")
        self.reject(self.raw, "create")
        self.reject(self.raw, "preview", output=self.output, profile=self.writer.profile)
        self.reject(self.raw, "create", output=self.output, profile=self.writer.profile)
        self.reject(self.multi, "preview", profile=self.writer.profile)
        self.reject(b"{}", "create", output=self.output)
        changed = json.loads(self.raw)
        changed["params"]["od"] = 84
        self.reject(encode(changed), "preview", profile=self.writer.profile)

    def test_front_selection_failure_never_routes_to_background(self):
        self.select.side_effect = ValueError("ambiguous session")
        self.reject(self.raw, "preview")

    def test_output_must_be_absolute_and_new(self):
        for path in (Path("relative"), self.base, self.base/"missing"/"sub"):
            with self.subTest(path=path):
                self.reject(self.raw, "create", output=path)

    def test_outputs_and_parameters_are_bound(self):
        token = self.prepare(self.raw, "create", output=self.output)
        changed = json.loads(self.raw)
        changed["params"]["h"] = 11
        self.reject(encode(changed), "create", output=self.output, approval=token)
        self.reject(self.raw, "create", output=self.base/"other", approval=token)
        self.reject(self.multi, "create", output=self.output, approval=token)
        self.reject(self.raw, "preview", profile=self.writer.profile, approval=token)

    def test_batch_order_bound(self):
        token = self.prepare(self.multi, "create", output=self.output)
        data = json.loads(self.multi)
        data["items"].reverse()
        self.reject(encode(data), "create", output=self.output, approval=token)

    def test_background_installation_bound(self):
        token = self.prepare(self.raw, "create", output=self.output)
        self.reject(self.raw, "create", root=self.install("NX second"), output=self.output,
                    approval=token)
        (self.root / "NXBIN/run_journal.exe").write_bytes(b"changed file")
        self.reject(self.raw, "create", output=self.output, approval=token)
        self.select.assert_not_called()

    def test_same_path_python_update_invalidates_all_routes(self):
        binding = self.root / "NXBIN/python/NXOpen.pyd"
        binding.parent.mkdir()
        for raw, intent, kwargs, _ in self.routes():
            binding.write_bytes(b"version1")
            token = self.prepare(raw, intent, **kwargs)
            self.discovery.assert_called_with([self.root])
            binding.write_bytes(b"version2")
            self.assertNotEqual(token, self.prepare(raw, intent, **kwargs))
            self.reject(raw, intent, approval=token, **kwargs)

    def test_selected_root_rescanned_on_approval(self):
        with patch.object(dispatch.bridge_probe, "detect", return_value=(
                {"root": str(self.root)}, None, None)):
            draft = dispatch.dispatch(self.raw, "create", output=self.output)
            self.assertEqual(draft["status"], "prepared")
            self.version = "1872.1600"
            reply = dispatch.dispatch(self.raw, "create", output=self.output,
                                      approval=draft["fingerprint"])
            self.assertEqual(reply["error"], "approval_mismatch")
        self.assertEqual(self.discovery.call_count, 2)
        self.discovery.assert_called_with([self.root])
        self.no_execution()

    def test_invalid_inventory_rejected_before_session(self):
        row = dict(root=str(self.root), fingerprint="b"*64, runner_present=True)
        for rows in ([], [row, row], [dict(row, root=str(self.base))],
                     [dict(row, fingerprint="unknown")], [dict(row, fingerprint="B"*64)]):
            with patch.object(dispatch.compat_inventory, "scan", return_value=rows):
                self.reject(self.raw, "preview")
                self.reject(self.raw, "create", output=self.output)
        self.select.assert_not_called()

    def test_bound_implementation_dependencies(self):
        snapshot = dispatch._snapshot
        for raw, intent, kwargs, _ in self.routes():
            token = self.prepare(raw, intent, **kwargs)
            shared = ["compat_inventory.py", "bridge_probe.py", "Discover-NX.ps1", "batch_plan.py"]
            specific = (["Writer.cs", "NxModel.cs", "Plugin.cs", "Bridge.cs", "channel.py",
                         "session.py", "front_checks.py", "client.py"] if intent == "preview"
                        else ["build_journal.py", "measure_journal.py", "solid_ops.py", "batch_audit.py"])
            for filename in shared + specific:
                def changed(path, target=filename):
                    return ("a"*64,) if path.name == target else snapshot(path)
                with self.subTest(intent=intent, name=filename), patch.object(
                        dispatch, "_snapshot", side_effect=changed):
                    result = dispatch.dispatch(raw, intent, self.root, approval=token, **kwargs)
                    self.assertEqual(result.get("error"), "approval_mismatch")
                    self.no_execution()

    def test_session_identity_and_seq_bound(self):
        token = self.prepare(self.raw, "preview", profile=self.writer.profile)
        for change in (dict(session_pid=7202), dict(work_part_tag="9999"),
                       dict(seq=8, remaining=142)):
            with self.subTest(change=change):
                self.select.return_value = (self.writer, dict(self.state, **change))
                self.reject(self.raw, "preview", profile=self.writer.profile, approval=token)
        other = SimpleNamespace(profile="res" + "c"*24)
        self.select.return_value = (other, self.state.copy())
        self.reject(self.raw, "preview", profile=other.profile, approval=token)

    def dispatch_once(self, failure=False):
        for raw, intent, kwargs, target in self.routes():
            with self.subTest(intent=intent, engine=target._mock_name):
                for mock in self.engines:
                    mock.reset_mock()
                token = self.prepare(raw, intent, **kwargs)
                if failure:
                    target.side_effect = OSError("unknown execution outcome")
                result = dispatch.dispatch(raw, intent, self.root, approval=token, **kwargs)
                self.assertEqual(result["status"], "uncertain", result)
                self.assertIs(result["retry_allowed"], False)
                target.assert_called_once()
                for mock in self.engines:
                    if mock is not target:
                        mock.assert_not_called()
                if intent == "preview":
                    target.assert_called_once_with(raw, self.writer, allow_preview=True,
                                                   expected_status=self.state)
                else:
                    target.assert_called_once_with(raw, self.root, self.output, allow_write=True)

    def test_uncertain_never_falls_back(self):
        self.dispatch_once()

    def test_exception_never_falls_back(self):
        self.dispatch_once(failure=True)


if __name__ == "__main__":
    unittest.main()
