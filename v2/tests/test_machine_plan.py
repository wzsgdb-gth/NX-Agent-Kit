"""Only static inventory stubs. No process, SDK, licence or plug-in loading."""
import io
import json
from pathlib import Path
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, call, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import machine_plan as machine


class MachinePlan(unittest.TestCase):
    def setUp(self):
        self.one = dict(root=str(Path.cwd() / "NX 1872"), version="1872.1500",
                        fingerprint="1"*64, runner_present=True)
        self.two = dict(root=str(Path.cwd() / "NX 其他"), version="2",
                        fingerprint="2"*64, runner_present=False)
        self.identity = Mock(return_value="a"*64)
        self.enterContext(patch.dict(sys.modules, preview_build=SimpleNamespace(identity=self.identity)))
        for name in ("subprocess.run", "subprocess.Popen", "os.system"):
            self.enterContext(patch(name, side_effect=AssertionError("static only")))

    def test_unique_and_missing(self):
        empty = machine.describe([])
        self.assertEqual(empty["selection"], "missing")
        self.assertIsNone(empty["selected_root"])
        self.identity.assert_not_called()
        report = machine.describe([self.one])
        self.assertEqual(json.loads(json.dumps(report)), report)
        self.assertEqual(report["selection"], "unique")
        self.assertEqual(report["selected_root"], self.one["root"])
        self.assertTrue(report["static_only"])
        for key in ("license_checked", "nx_started", "execution_authorized"):
            self.assertIs(report[key], False)
        item, = report["installations"]
        for key, value in self.one.items():
            self.assertEqual(item[key], value)
        self.assertEqual(item["background"]["next_action"], "model.py plan <plan> --intent create")
        self.assertEqual(item["preview"]["build_key"], "a"*64)
        self.assertEqual(item["preview"]["next_action"],
                         "preview_ready.py prepare --store <store> --build-key <build_key>")

    def test_independent_channels_and_no_default(self):
        self.identity.side_effect = [FileNotFoundError("private file"), "b"*64]
        report = machine.describe([self.one, self.two])
        self.assertEqual(report["selection"], "ambiguous")
        self.assertIsNone(report["selected_root"])
        self.assertNotIn("private file", json.dumps(report))
        first, second = report["installations"]
        self.assertIsNotNone(first["background"]["next_action"])
        self.assertIsNone(first["preview"]["build_key"])
        self.assertIsNone(first["preview"]["next_action"])
        self.assertIsNone(second["background"]["next_action"])
        self.assertEqual(second["preview"]["build_key"], "b"*64)
        self.assertEqual(self.identity.call_args_list, [call(self.one), call(self.two)])

    def test_unusable_key_does_not_disable_runner(self):
        for invalid in (None, "0", "X"*64, 0):
            self.identity.return_value = invalid
            item, = machine.describe([self.one])["installations"]
            self.assertIsNone(item["preview"]["build_key"])
            self.assertEqual(item["background"]["status"], "runner_present")

    def test_reject_invalid_inventory(self):
        for rows in (None, [None], [{}], [self.one, self.one], [dict(self.one, runner_present=1)],
                     [dict(self.one, fingerprint="bad")], [dict(self.one, root="relative")]):
            with self.assertRaises(ValueError):
                machine.describe(rows)

    def cli(self, args, snapshots, expected):
        output = io.StringIO()
        with patch.object(sys, "argv", ["machine_plan.py", *args]), patch.object(sys, "stdout", output):
            with patch.object(machine.compat_inventory, "scan", side_effect=snapshots) as scan:
                self.assertEqual(machine.main(), expected)
        return json.loads(output.getvalue()), scan.call_args_list

    def test_repeat_roots_and_auto_discovery(self):
        roots = [Path(self.one["root"]), Path(self.two["root"])]
        rows = [self.one, self.two]
        data, calls = self.cli(["--root", str(roots[0]), "--root", str(roots[1])], [rows, rows], 0)
        self.assertEqual(calls, [call(roots), call(roots)])
        self.assertIsNone(data["selected_root"])
        data, calls = self.cli([], [[], []], 0)
        self.assertEqual(calls, [call([]), call([])])
        self.assertEqual(data["installations"], [])

    def test_changed_installation_or_build_inputs(self):
        data, _ = self.cli([], [[self.one], [dict(self.one, fingerprint="f"*64)]], 2)
        self.assertEqual(data["status"], "rejected")
        self.assertNotIn("installations", data)
        self.identity.side_effect = ["a"*64, "b"*64]
        data, _ = self.cli([], [[self.one], [self.one]], 2)
        self.assertEqual(data["status"], "rejected")


if __name__ == "__main__":
    unittest.main()
