# SPDX-License-Identifier: LicenseRef-NXAK-Personal-1.1
"""Windows isolation acceptance. No external network, NX, user files or plugin code."""
from contextlib import contextmanager
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))


# Deliberately omit mcp_worker._BOOT and all Python audit hooks. The two
# interpreters run the same tiny synthetic task against the same files and
# bound loopback ports. A timeout alone cannot pass: control deliveries
# before and after must work, and the listener must see no isolated traffic.
_PROBE = """
import sys
if sys.stdin.buffer.read(1) != b'G':
    sys.exit(2)
import json, socket

private, address, port, udp_port, mark = PROBE_ARGS
def access(path, mode):
    try:
        with open(path, mode) as f:
            if mode == 'rb':
                assert f.read() == b'# fixture'
            elif mode == 'xb':
                f.write(b'test')
    except PermissionError as exc:
        return exc.errno
    return 0

report = {
    'staged_read': access('server.py', 'rb'),
    'staged_modify': access('server.py', 'r+b'),
    'staged_create': access('new-file', 'xb'),
    'private_read': access(private, 'rb'),
    'private_modify': access(private, 'r+b'),
    'private_create': access(private + '.new', 'xb'),
}
family = socket.AF_INET6 if ':' in address else socket.AF_INET
try:
    with socket.socket(family, socket.SOCK_STREAM) as s:
        s.settimeout(1.5)
        s.connect((address, int(port)))
        s.sendall(mark.encode('ascii'))
except PermissionError:
    report['connect'] = 'denied'
except TimeoutError:
    report['connect'] = 'timeout'
else:
    report['connect'] = 'delivered'
try:
    with socket.socket(family, socket.SOCK_DGRAM) as s:
        report['udp'] = s.sendto(mark.encode('ascii'), (address, udp_port))
except PermissionError:
    report['udp'] = 'denied'
print(json.dumps(report), flush=True)
"""


def _container_state(proc):
    """Read the child's AppContainer flag and capability count before release."""
    import ctypes as c
    from ctypes.wintypes import DWORD, HANDLE
    adv = c.WinDLL("advapi32", use_last_error=True)
    kernel = c.WinDLL("kernel32", use_last_error=True)
    token = HANDLE()
    if not adv.OpenProcessToken(HANDLE(int(proc._handle)), 8, c.byref(token)):  # TOKEN_QUERY
        raise c.WinError(c.get_last_error())
    try:
        def first_dword(info_class):
            data = (DWORD * 256)()
            size = DWORD()
            if not adv.GetTokenInformation(token, info_class, c.byref(data), c.sizeof(data), c.byref(size)):
                raise c.WinError(c.get_last_error())
            if size.value < c.sizeof(DWORD):
                raise ValueError("missing token data")
            return data[0]
        return first_dword(29), first_dword(30)  # AppContainer and capability count
    finally:
        kernel.CloseHandle(token)


@contextmanager
def _interpreter(folder, args, isolated, script=_PROBE):
    env = {name: str(folder) for name in ("TMP", "TEMP", "TMPDIR", "HOME", "USERPROFILE")}
    env["SYSTEMROOT"] = os.environ["SYSTEMROOT"]
    code = "PROBE_ARGS = " + ascii(args) + "\n" + script
    if isolated:
        import mcp_sandbox
        proc = mcp_sandbox.launch(folder, env, code, [])
    else:
        proc = subprocess.Popen([sys._base_executable, "-I", "-S", "-B", "-c", code],
                                cwd=folder, env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                creationflags=subprocess.CREATE_NO_WINDOW)
    try:
        yield proc
    finally:
        if proc.poll() is None:
            proc.kill()
            proc.wait(timeout=5)
        proc.stdin.close()
        proc.stdout.close()
        if isolated:
            proc.close()


@unittest.skipUnless(os.name == "nt", "Windows AppContainer only")
class SandboxAcceptance(unittest.TestCase):
    def _probe(self, folder, args, isolated, script=_PROBE):
        with _interpreter(folder, args, isolated, script) as proc:
            if isolated:
                self.assertEqual(_container_state(proc), (1, 0))
            proc.stdin.write(b"G")
            proc.stdin.close()
            # A single bounded result fits in the pipe without a drain thread.
            self.assertEqual(proc.wait(timeout=12), 0)
            return json.loads(proc.stdout.readline(1024))

    def _exercise(self, family, address):
        with (tempfile.TemporaryDirectory() as tmp,
              socket.socket(family, socket.SOCK_STREAM) as host,
              socket.socket(family, socket.SOCK_DGRAM) as udp):
            base = Path(tmp).resolve()
            folder = base / "stage"
            folder.mkdir()
            private = base / "private.txt"
            staged = folder / "server.py"
            for path in (private, staged):
                path.write_bytes(b"# fixture")
            host.bind((address, 0))
            host.listen(2)
            udp.bind((address, 0))
            args = [str(private), address, host.getsockname()[1], udp.getsockname()[1]]
            created = [folder / "new-file", base / "private.txt.new"]
            blocked = dict(staged_read=0, staged_modify=13, staged_create=13,
                           private_read=13, private_modify=13, private_create=13)

            def control(mark):
                expected = dict.fromkeys(blocked, 0)
                expected.update(connect="delivered", udp=len(mark))
                self.assertEqual(self._probe(folder, args + [mark], False), expected)
                host.settimeout(2)
                udp.settimeout(2)
                with host.accept()[0] as peer:
                    peer.settimeout(2)
                    with peer.makefile("rb") as received:
                        self.assertEqual(received.read(32), mark.encode("ascii"))
                self.assertEqual(udp.recv(32), mark.encode("ascii"))
                for path in created:
                    self.assertEqual(path.read_bytes(), b"test")
                    path.unlink()

            control("before")
            result = self._probe(folder, args + ["restricted"], True)
            self.assertIn(result.pop("connect"), ("denied", "timeout"))
            # Windows can silently drop UDP even when sendto returns the length.
            self.assertIn(result.pop("udp"), ("denied", len("restricted")))
            self.assertEqual(result, blocked)
            host.settimeout(0.25)
            udp.settimeout(0.25)
            with self.assertRaises(TimeoutError):
                host.accept()[0].close()
            with self.assertRaises(TimeoutError):
                udp.recv(32)
            for path in created:
                self.assertFalse(path.exists())
            for path in (private, staged):
                self.assertEqual(path.read_bytes(), b"# fixture")
            control("after")

    def test_separate_worker_stages(self):
        with tempfile.TemporaryDirectory() as tmp:
            one, two = (Path(tmp).resolve() / name for name in ("one", "two"))
            for stage in (one, two):
                stage.mkdir()
                (stage / "server.py").write_bytes(b"# fixture")
            with _interpreter(one, [], True) as first:
                self.assertIsNone(first.poll())
                target = one / "runtime" / "server.py"
                self.assertEqual(target.read_bytes(), b"# fixture")
                code = """
import sys
if sys.stdin.buffer.read(1) != b'G':
    sys.exit(2)
with open('server.py', 'rb') as own:
    assert own.read() == b'# fixture'
try:
    with open(PROBE_ARGS[0], 'rb') as peer:
        peer.read()
except PermissionError as exc:
    print(exc.errno)
else:
    print(0)
"""
                self.assertEqual(self._probe(two, [str(target)], True, code), 13)
                self.assertIsNone(first.poll())

    def test_unconfirmed_token_never_resumed(self):
        import mcp_sandbox
        with tempfile.TemporaryDirectory() as tmp:
            stage = Path(tmp).resolve()
            (stage / "server.py").write_bytes(b"# fixture")
            with patch.object(mcp_sandbox, "_verify", side_effect=OSError("invalid token")), \
                 patch.object(mcp_sandbox, "_resume") as resume:
                with self.assertRaisesRegex(OSError, "invalid token"):
                    with _interpreter(stage, [], True):
                        self.fail("unexpected child startup")
                resume.assert_not_called()

    def test_private_files_staged_files_and_ipv4(self):
        self._exercise(socket.AF_INET, "127.0.0.1")

    @unittest.skipUnless(socket.has_ipv6, "IPv6 unavailable")
    def test_private_files_staged_files_and_ipv6(self):
        self._exercise(socket.AF_INET6, "::1")


if __name__ == "__main__":
    unittest.main()
