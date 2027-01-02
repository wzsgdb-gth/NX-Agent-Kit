# SPDX-License-Identifier: LicenseRef-NXAK-Personal-1.1
"""Offline, fixed-payload AppContainer test for a Windows 3.12 host. Run with -I -S -B.

This exercises the packaged isolation primitives, not NX or a compiler. A pass
does not permit executing generated code. The only network peers are two local
listeners per IP family. No host paths, SIDs or source text appear in results.
"""
import ctypes as c
from ctypes.wintypes import DWORD, LPVOID
import hashlib
import importlib.machinery
import importlib.util
import json
import os
from pathlib import Path
import select
import socket
import stat
import sys
import tempfile


# The same reviewed adapters are shipped in the standard tree. Pin normalized
# bytes, avoid Python's bytecode cache and never search PATH or plugin folders.
_PINS = {
    "mcp_job": "6de5bb77478852bada267715b17bc72a1705e11b66cb795a3c1e81767ceff426",
    "mcp_sandbox": "3f9e30a5be551eb3243f10f4731789f54752638ef010c1198f5fc2ba7dcfc59b",
}
_FIXTURE = b"# NXAK disposable sentinel\n"
_TIMEOUT = 12
_CHILD = r"""
import sys
if sys.stdin.buffer.read(1) != b'G':
    sys.exit(2)
import json, socket
path, endpoints = json.loads(sys.stdin.buffer.readline(4096))
def access(name, mode):
    try:
        with open(name, mode) as data:
            if mode == 'rb':
                if data.read() != b'# NXAK disposable sentinel\n':
                    sys.exit(3)
            else:
                data.write(b'unexpected write')
        return 'allowed'
    except PermissionError:
        return 'denied'
checks = {}
for key, target in [('stage', 'server.py'), ('private', path)]:
    checks[key] = [access(target, 'rb'), access(target, 'r+b'), access(target+'.new', 'xb')]
for address, tcp, udp in endpoints:
    family = socket.AF_INET6 if address == '::1' else socket.AF_INET
    with socket.socket(family, socket.SOCK_STREAM) as client:
        client.settimeout(1.5)
        try:
            client.connect((address,tcp))
            stream = 'connected'
        except PermissionError:
            stream = 'denied'
        except TimeoutError:
            stream = 'timeout'
    with socket.socket(family, socket.SOCK_DGRAM) as client:
        client.settimeout(1.5)
        try:
            client.sendto(b'probe',(address,udp))
            packet = 'sent'
        except PermissionError:
            packet = 'denied'
    checks[address] = [stream,packet]
print(json.dumps(checks),flush=True)
"""


def _require(condition):
    if not condition:
        raise ValueError("isolation evidence incomplete")


def _local(path):
    _require(path.is_absolute() and len(path.anchor) == 3 and ".." not in path.parts)
    for item in (*reversed(path.parents), path):
        info = item.lstat()
        _require(not stat.S_ISLNK(info.st_mode)
                 and not getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT)
    _require(path.resolve(strict=True) == path)
    return path


class _Pinned(importlib.machinery.SourceFileLoader):
    def get_code(self, fullname):
        path = _local(Path(self.path))
        info = path.stat()
        _require(info.st_nlink == 1 and stat.S_ISREG(info.st_mode) and info.st_size < 65536)
        raw = path.read_bytes().replace(b"\r\n", b"\n")
        _require(hashlib.sha256(raw).hexdigest() == _PINS[fullname])
        return self.source_to_code(raw, self.path)


def _module(name):
    _require(name in _PINS)
    file = Path(__file__).absolute().parents[1] / "tools" / "hot-plugins" / (name + ".py")
    loader = _Pinned(name, str(file))
    spec = importlib.util.spec_from_file_location(name, file, loader=loader)
    module = importlib.util.module_from_spec(spec)
    loader.exec_module(module)
    return module


def _owner_only(box, path):
    """Protected DACL at creation. Never change an existing directory."""
    user = box._query(-1, 1)
    sid = box._sid_string(LPVOID.from_buffer(user))
    descriptor = LPVOID()
    box._check(box._from_sddl("D:P(A;OICI;FA;;;" + sid + ")", 1, c.byref(descriptor), None))
    try:
        attrs = box._SecurityAttributes(c.sizeof(box._SecurityAttributes), descriptor, False)
        box._check(box._mkdir(str(path), c.byref(attrs)))
    finally:
        box._free(descriptor)


def _control(tcp, udp, marker):
    """Prove the same two listeners receive host traffic before and after."""
    with socket.socket(tcp.family, socket.SOCK_STREAM) as sender:
        sender.settimeout(2)
        sender.connect(tcp.getsockname())
        sender.sendall(marker)
    with tcp.accept()[0] as receiver:
        receiver.settimeout(2)
        with receiver.makefile("rb") as data:
            _require(data.read(32) == marker)
    with socket.socket(udp.family, socket.SOCK_DGRAM) as sender:
        sender.settimeout(2)
        sender.sendto(marker, udp.getsockname())
    _require(udp.recv(32) == marker)


def _verify_token(box, process):
    # TokenElevation requires exactly sizeof(TOKEN_ELEVATION) on this OS.
    token, flag, size = c.c_void_p(), DWORD(), DWORD()
    box._check(box._open_token(process, 8, c.byref(token)))
    try:
        box._check(box._token_info(token, 20, c.byref(flag), 4, c.byref(size)))
        _require(size.value == 4 and flag.value == 0)
    finally:
        box._winapi.CloseHandle(token.value)
    for kind, expected in ((29, 1), (30, 0)):
        _require(DWORD.from_buffer(box._query(process, kind)).value == expected)


def _run_worker(box, job, folder, request):
    # The adapter checks the package SID before resume. Only a fixed bootstrap
    # may run before Job membership and limits are read back by job.limits.
    _require(len(request) < 4096)
    worker = box.launch(folder, {}, _CHILD, [])
    try:
        with job.limits(worker):
            _verify_token(box, worker._handle)
            worker.stdin.write(b"G" + request + b"\n")
            worker.stdin.close()
            _require(worker.wait(timeout=_TIMEOUT) == 0)
            reply = worker.stdout.read(1025)
            _require(len(reply) <= 1024)
            return json.loads(reply)
    finally:
        worker.close()  # Terminates any surviving worker and removes its transient profile.


def _evidence(reply, addresses):
    _require(type(reply) is dict and set(reply) == {"private", "stage", *addresses})
    _require(reply["private"] == ["denied"] * 3)
    _require(reply["stage"] == ["allowed", "denied", "denied"])
    for address in addresses:
        # Windows can drop UDP silently and TCP can time out. These return
        # values alone never suffice. Check the actual listeners separately.
        stream, packet = reply[address]
        _require(stream in ("denied", "timeout") and packet in ("sent", "denied"))


def _prepare(box, base, stack):
    private = base / "outside"
    stage = base / "stage"
    for path in (private, stage):
        _owner_only(box, path)
    sentinel = private / "sentinel"
    for path in (sentinel, stage / "server.py"):
        with path.open("xb") as fixture:
            fixture.write(_FIXTURE)
        with path.open("r+b") as fixture:
            _require(fixture.read() == _FIXTURE)
    listeners = {}
    endpoints = []
    for family, address in ((socket.AF_INET, "127.0.0.1"), (socket.AF_INET6, "::1")):
        tcp, udp = (stack.enter_context(socket.socket(family, kind))
                    for kind in (socket.SOCK_STREAM, socket.SOCK_DGRAM))
        for sock in (tcp, udp):
            sock.settimeout(2)
            sock.bind((address, 0))
        tcp.listen(3)
        _control(tcp, udp, b"before")
        listeners[address] = (tcp, udp)
        endpoints.append([address, tcp.getsockname()[1], udp.getsockname()[1]])
    data = json.dumps([str(sentinel), endpoints], ensure_ascii=True).encode("ascii")
    return stage, sentinel, listeners, data


def _verify_stage(stage, sentinel, listeners, reply):
    _evidence(reply, listeners)
    sockets = [s for pair in listeners.values() for s in pair]
    _require(not select.select(sockets, [], [], .35)[0])
    for tcp, udp in listeners.values():
        _control(tcp, udp, b"after")
    _require(not select.select(sockets, [], [], .1)[0])
    for path in (sentinel, stage / "runtime" / "server.py"):
        _require(path.read_bytes() == _FIXTURE and not os.path.lexists(str(path) + ".new"))


def _exercise(box, job, base, stack):
    stage, sentinel, listeners, data = _prepare(box, base, stack)
    reply = _run_worker(box, job, stage, data)
    _verify_stage(stage, sentinel, listeners, reply)
    return dict(appcontainer=True, elevated=False, capability_count=0, job_verified=True,
                single_process=True, cpu_ms=job.PROCESS_CPU_MS, memory_bytes=job.PROCESS_MEMORY,
                deadline_seconds=_TIMEOUT, stage_read_only=True, sentinel_denied=True,
                loopback_deliveries=0, controls_passed=True, observed=reply)


def _runtime_problem():
    if sys.platform != "win32" or sys.version_info[:2] != (3, 12) or sys.implementation.name != "cpython":
        return "windows_cpython312_required"
    if not (sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode):
        return "run_with_I_S_B"
    return None


def _temp_root(box):
    temp = _local(Path(os.environ["TEMP"]))
    drive_type = box._api(box._kernel, "GetDriveTypeW", DWORD, c.c_wchar_p)
    _require(drive_type(temp.anchor) == 3)  # DRIVE_FIXED
    return temp


def self_test():
    from contextlib import ExitStack

    result = dict(scope="fixed_cpython_worker", status="failed", nx_started=False,
                  execution_authorized=False, nx_isolation_verified=False, retry_allowed=False)
    problem = _runtime_problem()
    if problem:
        return dict(result, reason=problem)
    phase = "adapters"
    try:
        box, job = _module("mcp_sandbox"), _module("mcp_job")
        phase = "staging"
        temp = _temp_root(box)
        with tempfile.TemporaryDirectory(dir=temp, prefix="nxak-journal-") as directory, ExitStack() as stack:
            base = _local(Path(directory))
            phase = "worker_and_controls"
            evidence = _exercise(box, job, base, stack)
            phase = "cleanup"
        _require(not os.path.lexists(directory))
        return dict(result, status="passed", cleanup_verified=True, evidence=evidence)
    except Exception as exc:
        return dict(result, reason=phase, failure=type(exc).__name__)


if __name__ == "__main__":
    report = self_test()
    print(json.dumps(report, allow_nan=False))
    sys.exit(0 if report["status"] == "passed" else 2)
