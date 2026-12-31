"""Offline tests for the developer input audit. Never use a real listener."""
import hashlib
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(HERE))
import audit_workbuddy_inputs as audit
import nxak_contracts


class AuditTests(unittest.TestCase):
    def test_registration_without_runtime_discovery(self):
        manager = Mock()
        manager.list_tools.return_value = [SimpleNamespace(name="one", parameters={})]
        app = SimpleNamespace(_tool_manager=manager, list_tools=Mock(side_effect=AssertionError))
        self.assertEqual(audit.registered(app), {"one": {}})
        app.list_tools.assert_not_called()
        manager.list_tools.return_value *= 2
        with self.assertRaises(ValueError):
            audit.registered(app)

    def test_optional_sketch_registration_and_missing_module(self):
        with patch.object(audit.importlib, "import_module") as load:
            self.assertEqual(audit.optional_sketch(HERE), {})
            load.assert_not_called()
            code = ROOT / "v2"
            module = load.return_value
            module.__file__ = str(code / "workbuddy_sketch.py")
            manager = module.create.return_value._tool_manager
            manager.list_tools.return_value = [SimpleNamespace(name="sketch", parameters={})]
            with patch.object(Path, "exists", return_value=True), patch.object(
                    Path, "is_file", return_value=True):
                self.assertEqual(audit.optional_sketch(code), {"workbuddy_sketch": {"sketch": {}}})
                module.create.assert_called_once_with(code)
                module.__file__ = str(HERE / "workbuddy_sketch.py")
                with self.assertRaises(ValueError):
                    audit.optional_sketch(code)

    def test_priorities_and_unresolved_inputs(self):
        source = {"first": {}, "second": {}, "third": {}, "sketch": {}, "last": {},
                  "unknown": None, "absent": {}, "changed": {}}
        menus = {path: {} for path in audit.PRIORITY}
        for i, name in enumerate(("first", "second", "third", "sketch", "last")):
            for j, path in enumerate(audit.PRIORITY):
                menus[path][name] = {} if j >= i else {"changed": True}
        menus["native"]["changed"] = {"changed": True}
        roles = dict.fromkeys(menus["native"], "sample")

        def compare(old, new, role):
            return dict(added=[], removed=[], newly_required=[], no_longer_required=[],
                        structure=dict(equal=old == new, default_changes=["length"]))

        result = audit.summarize(source, roles, menus, compare)
        self.assertEqual(result["preferred_counts"], dict.fromkeys(audit.PRIORITY, 1))
        self.assertEqual(result["tools"]["first"]["matching_paths"], list(audit.PRIORITY))
        self.assertEqual(result["tools"]["second"]["preferred"], "workbuddy_runtime")
        self.assertEqual(result["tools"]["third"]["preferred"], "release_mcp")
        self.assertEqual(result["tools"]["sketch"]["preferred"], "workbuddy_sketch")
        self.assertEqual(result["tools"]["last"]["preferred"], "standalone_adapter")
        self.assertEqual(result["remaining_by_role"], {"sample": 1, "unassigned": 2})
        self.assertEqual(result["remaining_by_reason"],
                         {"defaults": 1, "no_exact_name": 1, "schema_unknown": 1})

    def test_repository_package_in_isolated_process(self):
        catalog = ROOT / "docs/tools.json"
        boot = """
import sys
from pathlib import Path
sys.path.insert(0, str(Path(sys.argv[1]) / 'v2'))
sys.path.insert(0, sys.argv[2])
import channel, serve, workbuddy_runtime, audit_workbuddy_inputs
def forbidden(*args, **kwargs):
    raise AssertionError('not registration-only')
channel.pin = channel.query = serve.query = forbidden
workbuddy_runtime.Runtime.list_tools = serve.BoundMenu.call_tool = forbidden
workbuddy_runtime.gui_available = workbuddy_runtime.runner_pin = forbidden
import json
print(json.dumps(audit_workbuddy_inputs.run(Path(sys.argv[1]), Path(sys.argv[3]))))
"""
        proc = subprocess.run(
            [sys.executable, "-I", "-B", "-c", boot, str(ROOT), str(HERE), str(catalog)],
            capture_output=True, timeout=60)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        result = json.loads(proc.stdout)
        self.assertEqual(result["catalog_sha256"], hashlib.sha256(catalog.read_bytes()).hexdigest())
        for key in ("cutover_allowed", "behavior_verified", "visibility_verified"):
            self.assertIs(result[key], False)
        self.assertNotIn("available_count", result)
        tools = result["tools"]
        self.assertEqual(set(tools), {t["name"] for t in json.loads(catalog.read_bytes())})
        self.assertEqual(result["catalog_count"], len(tools))
        self.assertEqual(len(tools), result["remaining_count"] + sum(result["preferred_counts"].values()))
        for group in ("remaining_by_role", "remaining_by_reason"):
            self.assertEqual(sum(result[group].values()), result["remaining_count"])
        self.assertIn("workbuddy_runtime", tools["nx_background_submit"]["matching_paths"])
        self.assertIn("workbuddy_runtime", tools["nx_check_body"]["matching_paths"])
        self.assertIn("release_mcp", tools["nx_save_part"]["matching_paths"])
        self.assertEqual(tools["nx_status"]["preferred"], "native")
        self.assertEqual(("workbuddy_sketch" in result["priority"]),
                         (ROOT / "v2/workbuddy_sketch.py").exists())
        self.assertEqual(tools["nx_status"]["matching_paths"][:3],
                         ["native", "workbuddy_runtime", "release_mcp"])
        for name in ("nx_measure", "nx_roller_conveyor_plan", "nx_sorting_cycle_plan"):
            # V2 preserves names and defaults but declares stricter bounds.
            self.assertNotIn("standalone_adapter", tools[name]["matching_paths"])
            change = tools[name]["differences"]["standalone_adapter"]
            self.assertEqual(change["status"], "same_fields_only")
            self.assertFalse(change["structure"]["equal"])
            self.assertTrue(change["structure"]["changed_fields"])
            self.assertEqual(change["structure"]["default_changes"], [])

    def test_reject_non_catalog(self):
        file = Path(self.enterContext(TemporaryDirectory())) / "single.json"
        file.write_bytes(json.dumps(nxak_contracts.measurement()).encode())
        proc = subprocess.run(
            [sys.executable, "-I", "-B", str(HERE / "audit_workbuddy_inputs.py"),
             "--package", str(ROOT), "--catalog", str(file)],
            capture_output=True, timeout=60)
        self.assertEqual(proc.returncode, 2)
        self.assertEqual(proc.stdout, b"")
        self.assertIn(b"Input audit failed", proc.stderr)


if __name__ == "__main__":
    unittest.main()
