"""Exercise only local self-contained synthetic servers over real stdio pipes."""
import json
import os
from pathlib import Path
import subprocess
import sys
import time
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import mcp_worker as worker


SERVER = r'''
import json, os, sys, time

def read(method):
    request = json.loads(sys.stdin.buffer.readline())
    assert request["method"] == method and request["jsonrpc"] == "2.0"
    return request

def answer(req, result):
    print(json.dumps({"jsonrpc":"2.0", "id":req["id"], "result":result}), flush=True)

init = read("initialize")
assert init["params"]["protocolVersion"] == "2025-06-18"
answer(init, {"protocolVersion":"2025-06-18", "capabilities":{"tools":{}},
              "serverInfo":{"name":"dummy","version":"1"}})
assert "id" not in read("notifications/initialized")
listing = read("tools/list")
tool = {"name":"echo", "inputSchema":{"type":"object"}}
answer(listing, {"tools":[tool]})
call = read("tools/call")
assert call["params"]["name"] == "echo"
assert sys.flags.isolated and sys.flags.no_site and sys.flags.dont_write_bytecode
assert os.environ["HOME"] == os.getcwd() == os.environ["TEMP"]
assert "NXAK_TEST_SECRET" not in os.environ and "PATH" not in os.environ
text = json.dumps(call["params"]["arguments"], sort_keys=True)
block = {"type":"text", "text":text}
answer(call, {"content":[block], "isError":False})
assert sys.stdin.buffer.read() == b""
'''


class Worker(unittest.TestCase):
    def setUp(self):
        self.procs = []
        backend, name = ((worker.mcp_sandbox, "launch") if os.name == "nt"
                         else (subprocess, "Popen"))
        launch = getattr(backend, name)

        def track(*args, **kwargs):
            proc = launch(*args, **kwargs)
            folder = Path(args[0] if os.name == "nt" else kwargs["cwd"])
            self.procs.append((proc, folder))
            return proc

        self.enterContext(patch.object(backend, name, side_effect=track))
        self.enterContext(patch.dict(os.environ, NXAK_TEST_SECRET="synthetic"))

    def tearDown(self):
        for proc, folder in self.procs:
            self.assertIsNotNone(proc.poll())
            self.assertFalse(folder.exists())

    def test_fresh_process_and_unicode(self):
        for args in ({"text":"孔径\n4", "list":[True, 1, None]}, {}):
            result = worker.invoke(SERVER.encode(), "echo", args)
            self.assertEqual(json.loads(result), args)
        self.assertEqual(len(self.procs), 2)
        self.assertNotEqual(self.procs[0][1], self.procs[1][1])

    def reject(self, source, timeout=3):
        before = len(self.procs)
        with self.assertRaisesRegex(ValueError, "^mcp_call_failed_no_retry$"):
            worker.invoke(source.encode(), "echo", {}, timeout=timeout)
        self.assertEqual(len(self.procs), before + 1)

    def test_computation_guard_applies_to_probe_and_call(self):
        from tempfile import TemporaryDirectory

        with TemporaryDirectory() as tmp:
            local = Path(tmp) / "test.py"
            local.write_text("pass", encoding="utf8")
            for statement in (
                f"open({ascii(str(local))}, 'rb')",
                "open('output.txt', 'w')",
                "import os; os.mkdir('output')",
                "import socket; socket.socket()",
                "import ctypes; ctypes.CDLL(None)",
            ):
                for operation, args in ((worker.probe, ()), (worker.invoke, ({},))):
                    with self.subTest(statement=statement, operation=operation.__name__):
                        before = len(self.procs)
                        with self.assertRaisesRegex(ValueError, "^mcp_call_failed_no_retry$"):
                            operation((statement + "\n" + SERVER).encode(), "echo", *args)
                        self.assertEqual(len(self.procs), before + 1)
                        self.assertEqual(self.procs[-1][0].returncode, 73)

    def test_guard_keeps_standard_library_calculations(self):
        source = "import statistics, fractions, decimal, math\n" + SERVER
        self.assertEqual(worker.invoke(source.encode(), "echo", {}), "{}")

    def test_bad_handshake_or_listing_never_calls(self):
        for old, new in [
            ('"protocolVersion":"2025-06-18"', '"protocolVersion":"old"'),
            ('"tools":{}', '"tools":False'),
            ('"name":"echo"', '"name":"other"'),
            ('"tools":[tool]', '"tools":[tool,tool]'),
            ('"tools":[tool]', '"tools":[tool],"nextCursor":"next"'),
            ('"type":"object"', '"type":"string"'),
        ]:
            with self.subTest(new=new):
                self.reject(SERVER.replace(old, new))

    def test_invalid_call_result_or_exit(self):
        for old, new in [
            ('"isError":False', '"isError":True'),
            ('"type":"text"', '"type":"image"'),
            ('"text":text', '"text":False'),
            ('"text":text', '"text":"x"*16385'),
            ('[block]', '[block,block]'),
            ('"id":req["id"]', '"id":True'),
            ('"result":result', '"result":result, "error":{}'),
        ]:
            with self.subTest(new=new):
                self.reject(SERVER.replace(old, new))
        self.reject(SERVER + "\nsys.exit(3)")
        self.reject(SERVER + "\nprint('trailing')")

    def test_bounded_malformed_output_and_early_exit(self):
        for source in ("pass", "print('x'*1000000)", "print('not json')",
                       "print('{\"jsonrpc\":\"2.0\",\"id\":1,\"id\":1,\"result\":{}}')",
                       "import sys;sys.stdout.buffer.write(b'\\xff\\n')"):
            self.reject(source)

    def test_worker_is_the_actual_interpreter(self):
        # Check the process boundary even with -S, which hides the venv prefix.
        source = SERVER.replace('"text":text', '"text":str(os.getpid())')
        pid = worker.invoke(source.encode(), "echo", {})
        (proc, folder), = self.procs
        self.assertEqual(pid, str(proc.pid))
        self.assertFalse(folder.exists())

    @unittest.skipUnless(os.name == "nt", "Windows AppContainer only")
    def test_failed_container_never_releases_or_falls_back(self):
        for operation, args in ((worker.probe, ()), (worker.invoke, ({},))):
            with (self.subTest(operation=operation.__name__),
                  patch.object(worker.mcp_sandbox, "launch", side_effect=OSError()) as launch,
                  patch.object(subprocess, "Popen") as fallback,
                  patch.object(worker, "_exchange") as exchange):
                with self.assertRaisesRegex(ValueError, "^mcp_call_failed_no_retry$"):
                    operation(SERVER.encode(), "echo", *args)
                launch.assert_called_once()
                fallback.assert_not_called()
                exchange.assert_not_called()
                self.assertFalse(Path(launch.call_args.args[0]).exists())

    def test_failed_limits_never_release_server_or_retry(self):
        from tempfile import TemporaryDirectory

        with TemporaryDirectory() as tmp:
            marker = Path(tmp).resolve() / "server-started"
            source = ("with open(" + ascii(str(marker)) + ", 'xb') as flag: flag.write(b'ran')\n"
                      + SERVER).encode()

            def deny(proc):
                # Give an incorrectly launched server time to write the external marker.
                try:
                    proc.wait(timeout=.25)
                except subprocess.TimeoutExpired:
                    pass
                raise OSError("synthetic limit failure")

            for operation, args in ((worker.probe, ()), (worker.invoke, ({},))):
                with self.subTest(operation=operation.__name__):
                    before = len(self.procs)
                    with patch.object(worker.mcp_job, "limits", side_effect=deny) as limits:
                        with self.assertRaisesRegex(ValueError, "^mcp_call_failed_no_retry$"):
                            operation(source, "echo", *args, timeout=3)
                    self.assertEqual(len(self.procs), before + 1)
                    proc, folder = self.procs[-1]
                    limits.assert_called_once_with(proc)
                    self.assertEqual(proc.args[1:5], ["-I", "-S", "-B", "-c"])
                    self.assertNotIn(str(marker), " ".join(proc.args))
                    self.assertFalse(marker.exists())
                    self.assertIsNotNone(proc.poll())
                    self.assertFalse(folder.exists())

    def test_bootstrap_preserves_server_script_identity(self):
        source = SERVER.replace('"text":text', '"text":json.dumps([sys.argv, __file__, __name__])')
        argv, script, name = json.loads(worker.invoke(source.encode(), "echo", {}))
        (proc, folder), = self.procs
        self.assertEqual(proc.args[1:5], ["-I", "-S", "-B", "-c"])
        self.assertEqual(name, "__main__")
        self.assertEqual(len(argv), 1)
        for value in (argv[0], script):
            self.assertEqual(folder / value, folder / "server.py")

    def test_cleanup_sharing_violation_does_not_replay(self):
        cleanup = worker.tempfile.TemporaryDirectory.cleanup
        calls = []
        def delayed(tmp):
            calls.append(tmp.name)
            if len(calls) == 1:
                error = PermissionError()
                error.winerror = 32
                raise error
            return cleanup(tmp)
        with patch.object(worker.tempfile.TemporaryDirectory, "cleanup", delayed):
            self.assertEqual(worker.invoke(SERVER.encode(), "echo", {}), "{}")
        self.assertEqual(len(self.procs), 1)
        self.assertEqual(calls[0], calls[1])

    def test_cleanup_only_retries_sharing_violations(self):
        from unittest.mock import Mock
        tmp = Mock()
        folder = Path.cwd()
        tmp.cleanup.side_effect = PermissionError()
        with self.assertRaises(PermissionError):
            worker._cleanup(tmp, folder, folder.lstat())
        tmp.cleanup.assert_called_once_with()
        busy = PermissionError()
        busy.winerror = 32
        tmp.cleanup.reset_mock()
        tmp.cleanup.side_effect = busy
        with patch.object(worker.time, "sleep"), self.assertRaises(PermissionError):
            worker._cleanup(tmp, folder, folder.lstat())
        self.assertEqual(tmp.cleanup.call_count, 6)

    def test_timeout_and_cleanup(self):
        start = time.monotonic()
        self.reject("import time;time.sleep(20)", timeout=.25)
        self.reject(SERVER + "\ntime.sleep(20)", timeout=.5)
        self.assertLess(time.monotonic() - start, 6)

    def test_invalid_inputs_do_not_launch(self):
        for src, tool, args, timeout in [
            (b"", "echo", {}, 1), (b"x"*65537, "echo", {}, 1), (b"\xff", "echo", {}, 1),
            (b"pass", "Echo", {}, 1), (b"pass", "a"*65, {}, 1), (b"pass", "echo", [], 1),
            (b"pass", "echo", {"x":"a"*16384}, 1), (b"pass", "echo", {"x":float("nan")}, 1),
            (b"pass", "echo", {1:False}, 1), (b"pass", "echo", {}, True),
            (b"pass", "echo", {}, 0), (b"pass", "echo", {}, float("inf")),
        ]:
            with self.assertRaises(ValueError):
                worker.invoke(src, tool, args, timeout=timeout)
        self.assertEqual(self.procs, [])


if __name__ == "__main__":
    unittest.main()
