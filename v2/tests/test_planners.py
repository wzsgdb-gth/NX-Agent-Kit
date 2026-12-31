"""Verify both packaged adapters plus the standard-library CLI without a V1 tree."""
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

V2 = Path(__file__).resolve().parents[1]
TOOLS = V2.parent / "tools/preview7"


def load_tests(loader, tests, pattern):
    original = sys.path[:]
    try:
        for stem in ("roller", "sorting"):
            path = TOOLS / ("test_" + stem + "_adapter.py")
            spec = importlib.util.spec_from_file_location("planner_" + stem, path)
            module = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(module)
            suite = loader.loadTestsFromModule(module)
            if not suite.countTestCases():
                raise RuntimeError("missing adapter cases")
            tests.addTests(suite)
    finally:
        sys.path[:] = original
    return tests


class PlannersCLI(unittest.TestCase):
    def invoke(self, *args, data=b"", code=0):
        with TemporaryDirectory() as tmp:
            result = subprocess.run([sys.executable, "-I", "-S", "-B", str(V2/"planners.py"), *args],
                                    input=data, capture_output=True, cwd=tmp, timeout=15,
                                    env=dict(os.environ, NXAK_V1_ROOT=str(Path(tmp)/"missing")))
        self.assertEqual(result.returncode, code, result.stderr)
        return json.loads(result.stdout)

    def test_list(self):
        schemas = self.invoke("list")
        self.assertEqual([s["name"] for s in schemas],
                         ["nx_roller_conveyor_plan", "nx_sorting_cycle_plan"])
        for schema in schemas:
            fields = schema["inputSchema"]["properties"]
            self.assertFalse(schema["inputSchema"]["additionalProperties"])
            defaults = {key: field["default"] for key, field in fields.items()}
            result = self.invoke("call", schema["name"])
            self.assertTrue(result["ok"])
            self.assertEqual(result, self.invoke("call", schema["name"],
                                                 "--arguments", json.dumps(defaults)))
            self.assertTrue(set(schema["outputSchema"]["required"]) <= result["result"].keys())

    def test_minimal_unpacked_core(self):
        import shutil
        with TemporaryDirectory() as tmp:
            here = Path(tmp) / "v2"
            adapters = here.parent / "tools" / "preview7"
            here.mkdir()
            adapters.mkdir(parents=True)
            for name in ("planners.py", "planning.py"):
                shutil.copy(V2 / name, here)
            for name in ("roller_adapter.py", "sorting_adapter.py", "nxak_contracts.py"):
                shutil.copy(TOOLS / name, adapters)
            cmd = [sys.executable, "-I", "-S", "-B", str(here / "planners.py")]
            listed = subprocess.run(cmd + ["list"], capture_output=True, check=True, timeout=15)
            self.assertEqual(json.loads(listed.stdout), self.invoke("list"))
            disabled = subprocess.run(cmd + ["serve"], capture_output=True, timeout=15)
            self.assertEqual(disabled.returncode, 2)
            self.assertIn(b"optional V2 MCP transport", disabled.stderr)

    def test_delay_matters(self):
        data = self.invoke("call", "nx_sorting_cycle_plan", "--arguments", "-",
                           data=b'{"gap_mm":160,"package_count":1}')
        self.assertEqual(data["engine"], "v2")
        result = data["result"]
        self.assertFalse(result["timing_feasible"])
        self.assertAlmostEqual(result["recovery_margin_s"], -.03)

    def test_bad_requests(self):
        for data in [b'{"gap_mm":0,"gap_mm":165}', b'{"package_count":0}', b"[]",
                     b"{}", b"x"*16385]:
            args = ["call", "nx_sorting_cycle_plan", "--arguments", "-"]
            if data == b"{}":
                self.assertTrue(self.invoke(*args, data=data)["ok"])
            else:
                self.assertEqual(self.invoke(*args, data=data, code=2)["error"]["code"],
                                 "NX_INVALID_ARGUMENT")
