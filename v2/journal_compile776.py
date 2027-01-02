# SPDX-License-Identifier: LicenseRef-NXAK-Personal-1.1
"""Host-side CPython 3.12 compile diagnostics only. Run with -I -S -B and UTF-8 stdin.

diagnose(source) accepts <= 65536 UTF-8 bytes or the equivalent str. It does not
resolve imports, validate NXOpen bindings, run source, or return bytecode.
Isolation failure, missing controls, resource exhaustion and malformed replies
all reject the request. Even syntax_valid is never an authorization.
"""
from contextlib import ExitStack
import hashlib
import json
import os
from pathlib import Path
import sys
import tempfile
import threading

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parent))

import journal_isolation776 as iso


LIMIT = 65536

# Constant argv. No source in the bootstrap, environment, file system or logs.
# The same process that ran the sentinel checks waits for the second gate.
_BOOT = iso._CHILD + r"""
def restrict(event, args):
    if event in ('open', 'exec', 'import') or event.startswith(('socket.', 'os.', 'subprocess.', 'ctypes.')):
        raise PermissionError('restricted operation')
sys.addaudithook(restrict)
if sys.stdin.buffer.read(1) != b'C':
    sys.exit(4)
size = int.from_bytes(sys.stdin.buffer.read(4), 'little')
data = sys.stdin.buffer.read(65537)
if not 0 < size == len(data) <= 65536:
    sys.exit(5)
source = data.decode('utf-8').removeprefix('\ufeff')
try:
    compile(source, '<journal>', 'exec', dont_inherit=True, optimize=0)
except SyntaxError as error:
    # SyntaxError.text, .msg and tracebacks may all contain user data.
    reason = 'invalid_syntax'
    for fragment, label in (("expected ':'", 'expected_colon'),
                            ('unterminated', 'unterminated_literal'),
                            ('was never closed', 'unclosed_delimiter'),
                            ('outside function', 'outside_function'),
                            ('indent', 'indentation'),
                            ('unmatched', 'unmatched_delimiter')):
        if fragment in error.msg:
            reason = label
            break
    reply = [reason, max(error.lineno or 0,0), max(error.offset or 0,0)]
else:
    reply = ['syntax_valid', 0, 0]
print(json.dumps(reply),flush=True)
"""


def _source(value):
    if type(value) not in (bytes, str) or not 0 < len(value) <= LIMIT:
        return None
    try:
        raw = value if type(value) is bytes else value.encode("utf-8")
        if len(raw) > LIMIT or b"\0" in raw or not raw.decode("utf-8").removeprefix("\ufeff").strip():
            return None
        return raw
    except UnicodeError:
        return None


def _parse(reply):
    iso._require(len(reply) <= 128)
    data = json.loads(reply)
    iso._require(type(data) is list and len(data) == 3)
    reason, line, column = data
    iso._require(reason in ("syntax_valid", "invalid_syntax", "expected_colon",
                            "unterminated_literal", "unclosed_delimiter", "outside_function",
                            "indentation", "unmatched_delimiter"))
    iso._require(all(type(i) is int and 0 <= i <= LIMIT + 1 for i in (line, column)))
    if reason == "syntax_valid":
        iso._require(line == column == 0)
        return dict(status="syntax_valid")
    return dict(status="syntax_error", reason=reason, line=line, column=column)


def _compile(box, job, base, stack, raw):
    # Bound the pipe reads and writes as well as the time spent compiling.
    stage, sentinel, listeners, request = iso._prepare(box, base, stack)
    iso._require(len(request) < 4096)
    worker = box.launch(stage, {}, _BOOT, [])
    expired = threading.Event()

    def timeout():
        expired.set()
        worker.kill()

    watchdog = threading.Timer(iso._TIMEOUT, timeout)
    try:
        with job.limits(worker):
            iso._verify_token(box, worker._handle)
            watchdog.start()
            try:
                worker.stdin.write(b"G" + request + b"\n")
                worker.stdin.flush()
                line = worker.stdout.readline(1025)
                iso._require(len(line) <= 1024 and line.endswith(b"\n"))
                iso._verify_stage(stage, sentinel, listeners, json.loads(line))
                iso._require(worker.poll() is None and not expired.is_set())
                packet = b"C" + len(raw).to_bytes(4, "little") + raw
                iso._require(worker.stdin.write(packet) == len(packet))
                worker.stdin.close()
                iso._require(worker.wait(timeout=iso._TIMEOUT) == 0)
                result = _parse(worker.stdout.read(129))
            finally:
                watchdog.cancel()
                watchdog.join()
            iso._require(not expired.is_set())
            return result
    finally:
        worker.close()


def diagnose(source):
    result = dict(scope="cpython312_compile_only", status="rejected", source_executed=False,
                  execution_authorized=False, nx_started=False, retry_allowed=False)
    raw = _source(source)
    if raw is None:
        return dict(result, reason="expected_nonempty_utf8_up_to_65536_bytes")
    result.update(source_sha256=hashlib.sha256(raw).hexdigest(), byte_count=len(raw))
    problem = iso._runtime_problem()
    if problem:
        return dict(result, reason=problem)
    phase = "adapters"
    try:
        box, job = iso._module("mcp_sandbox"), iso._module("mcp_job")
        phase = "staging"
        with tempfile.TemporaryDirectory(dir=iso._temp_root(box), prefix="nxak-compile-") as folder, \
                ExitStack() as stack:
            phase = "worker_or_controls_failed"
            checked = _compile(box, job, iso._local(Path(folder)), stack, raw)
            phase = "cleanup"
        iso._require(not os.path.lexists(folder))
        return dict(result, **checked, cleanup_verified=True, worker_checks_passed=True)
    except Exception:
        return dict(result, reason=phase)


if __name__ == "__main__":
    answer = diagnose(sys.stdin.buffer.read(LIMIT + 1)) if len(sys.argv) == 1 else diagnose(None)
    print(json.dumps(answer, allow_nan=False))
    sys.exit({"syntax_valid": 0, "syntax_error": 1}.get(answer["status"], 2))
