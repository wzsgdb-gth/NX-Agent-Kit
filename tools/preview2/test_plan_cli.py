"""Check the entry point with no NX, V1, plug-ins or site-packages available."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

HERE = Path(__file__).resolve().parent


class PlanCLI(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.root = Path(scratch.name)
        for name in ("plan.py", "plan_receipt.py", "flange_spec.py", "flange.json"):
            (self.root / name).write_bytes((HERE / name).read_bytes())

    def invoke(self, source, raw=b""):
        return subprocess.run([sys.executable, "-I", "-S", "-B", "plan.py", source],
                              input=raw, capture_output=True, cwd=self.root, timeout=10)

    def test_same_result_for_file_and_pipe(self):
        file = self.invoke("flange.json")
        pipe = self.invoke("-", (HERE / "flange.json").read_bytes())
        self.assertEqual(file.returncode, 0, file.stderr)
        self.assertEqual(pipe.returncode, 0, pipe.stderr)
        self.assertEqual(file.stdout, pipe.stdout)
        result = json.loads(file.stdout)
        self.assertEqual(result["request_id"], "flange-80")
        self.assertEqual(result["plan"]["expected"]["bounds_mm"], [-40,-40,0,40,40,10])
        self.assertFalse(result["retry_allowed"])
        self.assertEqual(len(list(self.root.iterdir())), 4)

    def test_limit_is_in_bytes(self):
        raw = (HERE / "flange.json").read_bytes().ljust(16384)
        self.assertEqual(self.invoke("-", raw).returncode, 0)
        reply = self.invoke("-", raw + b" ")
        self.assertEqual(reply.returncode, 2)
        self.assertEqual(json.loads(reply.stdout)["error"], "invalid_json")

    def test_missing_file(self):
        reply = self.invoke("missing.json")
        self.assertEqual(reply.returncode, 1)
        self.assertEqual(reply.stdout, b"")
        self.assertNotIn(b"Traceback", reply.stderr)
