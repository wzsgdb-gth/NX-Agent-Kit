"""Exercise the worker limits on disposable independent interpreters only."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
import os
from pathlib import Path
import subprocess
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import mcp_job


WINDOWS = os.name == "nt"
START = """
import sys
if sys.stdin.buffer.read(1) != b'!':
    sys.exit(2)
"""


@contextmanager
def child(script):
    # Avoid the second process created by the Windows virtualenv redirector.
    executable = sys._base_executable if WINDOWS else sys.executable
    with subprocess.Popen([executable, "-I", "-S", "-B", "-c", START + script],
                          stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                          creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)) as proc:
        try:
            yield proc
        finally:
            if proc.poll() is None:
                proc.kill()
                proc.wait(timeout=5)


class JobTests(unittest.TestCase):
    def run_probe(self, script):
        with child(script) as proc, mcp_job.limits(proc):
            out, err = proc.communicate(b"!", timeout=10)
            self.assertEqual(proc.returncode, 0, err)
            return out.strip()

    def test_active_process_limit(self):
        result = self.run_probe("""
import subprocess
try:
    subprocess.run([sys.executable, '-I', '-S', '-B', '-c', 'pass'],
                   check=True, timeout=5, creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
except OSError as exc:
    if getattr(exc, 'winerror', None) not in (5, 1816):
        raise
    print('denied')
else:
    print('started')
""")
        self.assertEqual(result, b"denied" if WINDOWS else b"started")

    @unittest.skipUnless(WINDOWS, "Windows jobs only")
    def test_lower_priority(self):
        priority = self.run_probe("""
import ctypes
kernel = ctypes.WinDLL('kernel32')
kernel.GetPriorityClass.argtypes = [ctypes.c_void_p]
print(kernel.GetPriorityClass(-1))
""")
        self.assertEqual(int(priority), 0x4000)

    @unittest.skipUnless(WINDOWS, "Windows jobs only")
    def test_user_cpu_limit(self):
        self.assertEqual(mcp_job.PROCESS_CPU_MS, 8000)
        with patch.object(mcp_job, "PROCESS_CPU_MS", 300), child("""
print("ready", flush=True)
while True:
    pass
""") as proc, mcp_job.limits(proc):
            # Job CPU time is enforced by periodic OS accounting.
            out, err = proc.communicate(b"!", timeout=20)
            self.assertEqual(out.strip(), b"ready", err)
            self.assertNotEqual(proc.returncode, 0)
            self.assertFalse(err)

    @unittest.skipUnless(WINDOWS, "Windows jobs only")
    def test_limit_readback_required_before_worker_start(self):
        original = mcp_job._query

        def mismatch(*args):
            original(*args)
            limits = mcp_job.c.cast(args[2], mcp_job.c.POINTER(mcp_job._ExtendedLimits))
            limits.contents.BasicLimitInformation.PerProcessUserTimeLimit = 0

        with child("print('unexpected')") as proc, patch.object(mcp_job, "_query", mismatch):
            with self.assertRaisesRegex(OSError, "limits not confirmed"):
                with mcp_job.limits(proc):
                    self.fail("worker gate must remain closed")
            self.assertEqual(proc.communicate(timeout=5)[0], b"")

    def test_memory_limit(self):
        self.assertEqual(mcp_job.PROCESS_MEMORY, 128 * 1024 * 1024)
        result = self.run_probe("""
import os
small = bytearray(1024 * 1024)
try:
    block = bytearray((160 if os.name == 'nt' else 2) * 1024 * 1024)
except MemoryError:
    print('denied')
else:
    print('allocated')
""")
        self.assertEqual(result, b"denied" if WINDOWS else b"allocated")

    def test_close_terminates_active_worker(self):
        with ThreadPoolExecutor(max_workers=1) as pool, child("""
print('ready', flush=True)
sys.stdin.buffer.read(1)
sys.exit(42)
""") as proc:
            with mcp_job.limits(proc):
                proc.stdin.write(b"!")
                proc.stdin.flush()
                self.assertEqual(pool.submit(proc.stdout.readline).result(timeout=8).strip(), b"ready")
                self.assertIsNone(proc.poll())
            # Keep stdin open so that only closing the job can end a Windows worker.
            if WINDOWS:
                self.assertNotEqual(proc.wait(timeout=5), 42)
            else:
                self.assertIsNone(proc.poll())
                proc.stdin.write(b".")
                proc.stdin.flush()
                self.assertEqual(proc.wait(timeout=5), 42)


if __name__ == "__main__":
    unittest.main()
