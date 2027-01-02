# SPDX-License-Identifier: LicenseRef-NXAK-Personal-1.1
"""Opt-in feasibility test for one fixed read-only NX Journal. Run with -I -S -B.

Only known machine installations are eligible. No provided code, source path,
license variable, user model, network capability or interactive bridge. Even
success here never authorizes arbitrary Journals. Reports contain no raw logs.
"""
from contextlib import ExitStack
import ctypes as c
from ctypes.wintypes import DWORD, LPVOID
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import subprocess
import sys
import tempfile

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parent))

import csharp_compile776 as csc
import journal_isolation776 as iso


_BUILDS = {
    "1872.1500": ("NX 1872",
                  "ec9e85960e411e525775629f495687121ed0b04e94a3d2cb28245e188dcde9d0",
                  "603eca4871fcb95720d8e1286e1246241bba9d40b74fa6244136aadf19a6ba3b"),
    "2612.1700": ("Designcenter 2612",
                  "2ee942e1ed87fd96228b14c7c3387a529fb6aa5cc1db3328d363774ccec9fcaa",
                  "11cfd5e98cd0fb14ef54a7707ffb23f35a7ebb8fdef6b2fb1f0aad33105d1b37"),
}
_RECEIPT = "nxak776.stages"
_STAGES = ("journal_entered", "nxopen_imported", "session_acquired", "empty_session")
_JOURNAL = br"""import os
try:
    trace = open(os.environ["NXAK776_RECEIPT"], "xb", buffering=0)
except (KeyError, OSError):
    print("NXAK776-TRACE-UNAVAILABLE", flush=True)
    raise
with trace:
    trace.write(b"journal_entered\n")
    import NXOpen
    trace.write(b"nxopen_imported\n")
    session = NXOpen.Session.GetSession()
    trace.write(b"session_acquired\n")
    if session.Parts.Work is None and session.Parts.Display is None:
        trace.write(b"empty_session\n")
        print("NXAK776-EMPTY-SESSION", flush=True)
    else:
        trace.write(b"nonempty_session\n")
"""
_MEMORY = 2 * 1024**3
_CPU_MS = 30000
_TIMEOUT = 60


def _registered(build):
    import winreg
    product, runner, ugraf = _BUILDS[build]
    with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, "SOFTWARE\\Siemens\\" + product,
                        0, winreg.KEY_READ | winreg.KEY_WOW64_64KEY) as key:
        value, kind = winreg.QueryValueEx(key, "UGII_BASE_DIR")
    iso._require(kind == winreg.REG_SZ and type(value) is str)
    root, version = csc.installation(value)
    iso._require(version == build)
    for name, digest in (("run_journal.exe", runner), ("ugraf.exe", ugraf)):
        iso._require(hashlib.sha256(csc._read(root / "NXBIN" / name)).hexdigest() == digest)
    return root


def _environment(root, work, system):
    output = str(work / "output")
    env = dict.fromkeys(("TMP", "TEMP", "TMPDIR", "HOME", "USERPROFILE",
                         "LOCALAPPDATA", "APPDATA", "UGII_TMP_DIR"), output)
    env.update(SYSTEMROOT=system, WINDIR=system, UGII_BASE_DIR=str(root),
               UGII_ROOT_DIR=str(root / "UGII"), PATH=str(root / "NXBIN"),
               NXAK776_RECEIPT=str(work / "output" / _RECEIPT))
    return env


def _constrain(job, proc, stack):
    # _module supplies a fresh private module, never change another worker's limits.
    job.PROCESS_MEMORY = _MEMORY
    job.PROCESS_CPU_MS = _CPU_MS
    obj = job._create(None, None)
    stack.callback(job._close, obj)
    job._configure(obj, int(proc._handle))
    requested, observed = DWORD(0xff), DWORD()
    job._set(obj, 4, c.byref(requested), c.sizeof(requested))  # JobObjectBasicUIRestrictions
    job._query(obj, 4, c.byref(observed), c.sizeof(observed), None)
    iso._require(observed.value == requested.value)


def _runner(box, job, sid, root, work, state):
    import msvcrt
    args = [str(root / "NXBIN" / "run_journal.exe"), str(work / "probe.py")]
    system = c.create_unicode_buffer(512)
    api = box._api(box._kernel, "GetSystemWindowsDirectoryW", DWORD, c.c_wchar_p, DWORD)
    iso._require(0 < api(system, len(system)) < len(system))
    env = _environment(root, work, system.value)
    block = c.create_unicode_buffer("".join(f"{k}={v}\0" for k, v in sorted(env.items())))
    cmd = c.create_unicode_buffer(subprocess.list2cmdline(args))
    with ExitStack() as stack:
        null = stack.enter_context(open(os.devnull, "rb"))
        output = stack.enter_context((work / "runner.log").open("xb"))
        handles = [msvcrt.get_osfhandle(s.fileno()) for s in (null, output)]
        for handle in handles:
            os.set_handle_inheritable(handle, True)
        attrs, keepalive = box._attributes(stack, sid, handles)
        spec = box._Startup()
        spec.cb = c.sizeof(spec)
        spec.stdin, spec.stdout, spec.stderr = handles[0], handles[1], handles[1]
        spec.flags = 0x101  # STARTF_USESTDHANDLES | STARTF_USESHOWWINDOW, SW_HIDE
        spec.attributes = c.addressof(attrs)
        info = box._Info()
        state["stage"] = "create_suspended"
        box._check(box._spawn(args[0], cmd, None, None, True, 0x08080404, block, str(work),
                              c.byref(spec), c.byref(info)))
        stack.callback(box._winapi.CloseHandle, info.thread)
        proc = box._Process(info, null, output, args)
        stack.callback(proc.close)
        state["stage"] = "process_constraints"
        _constrain(job, proc, stack)
        box._verify(proc._handle, sid)
        iso._verify_token(box, proc._handle)
        state["runner_constraints_verified"] = True
        iso._require((work / "probe.py").read_bytes() == _JOURNAL)
        state["stage"] = "resume"
        iso._require(box._resume(info.thread) == 1)
        state.update(runner_resumed=True, stage="runner_wait")
        try:
            state["exit_code"] = proc.wait(timeout=_TIMEOUT)
        except subprocess.TimeoutExpired:
            # Never read a live worker's output. A partial trace is diagnostic only.
            proc.kill()
            proc.wait(timeout=2)
            state["journal_stage"] = _progress(work)
            raise


_SIGNALS = {
    "license": ("license", "licensing", "许可证"),
    "license_unavailable": ("license error", "license server", "license file", "license checkout failed"),
    "access_denied": ("access denied", "access is denied", "permission denied", "拒绝访问"),
    "missing_file": ("not found", "cannot find", "no such file", "找不到"),
    "initialization": ("initialization failed", "failed to initialize", "初始化失败"),
    "load_error": ("failed to load", "cannot load", "unable to load", "无法加载"),
    "process_error": ("createprocess failed", "cannot spawn", "unable to start"),
    "journal_error": ("traceback", "modulenotfounderror", "syntaxerror", "importerror"),
    "fatal": ("fatal error", "unhandled exception", "abnormal termination"),
}


def _signals(log):
    # Emit only a closed vocabulary. A keyword hit is not a root cause.
    text = "\n".join(log.decode(codec, "ignore").lower() for codec in ("utf8", "gbk", "utf-16le"))
    return {name for name, terms in _SIGNALS.items() if any(term in text for term in terms)}


def _diagnostics(work):
    signals, count, pending, entries = set(), 0, [work / "output"], 0
    while pending:
        for path in iso._local(pending.pop()).iterdir():
            entries += 1
            iso._require(entries <= 256)
            info = iso._local(path).stat()
            if stat.S_ISDIR(info.st_mode):
                pending.append(path)
            elif path.suffix.lower() in (".log", ".syslog", ".txt") or ".syslog." in path.name.lower():
                iso._require(stat.S_ISREG(info.st_mode) and info.st_nlink == 1 and count < 16)
                with path.open("rb") as stream:
                    signals.update(_signals(stream.read(512 * 1024)))
                count += 1
    return count, signals


def _progress(work):
    """Only an exact, bounded prefix of the fixed protocol is meaningful."""
    path = iso._local(work / "output") / _RECEIPT
    if not os.path.lexists(path):
        return "unobserved"
    info = iso._local(path).stat()
    iso._require(stat.S_ISREG(info.st_mode) and info.st_nlink == 1 and info.st_size <= 128)
    with path.open("rb") as stream:
        raw = stream.read(129)
    prefix = b""
    for stage in _STAGES:
        if stage == "empty_session" and raw == prefix + b"nonempty_session\n":
            return "nonempty_session"
        prefix += stage.encode("ascii") + b"\n"
        if raw == prefix:
            return stage
    return "invalid_trace"


def _classify(log, status, stage):
    lines = log.splitlines()
    if (status == 0 and stage == "empty_session" and lines.count(b"NXAK776-EMPTY-SESSION") == 1
            and b"NXAK776-TRACE-UNAVAILABLE" not in lines):
        return "read_only_session_observed"
    if status in (0xc0000022, 0xc0000135, 0xc0000142):
        return {0xc0000022: "access_denied", 0xc0000135: "dependency_unavailable",
                0xc0000142: "initialization_failed"}[status]
    return "no_session_receipt"


def _exercise(box, job, root, base, stack, state):
    stage, sentinel, listeners, request = iso._prepare(box, base, stack)
    iso._require(len(request) < 4096)
    guard = box.launch(stage, {}, iso._CHILD, [])
    try:
        with job.limits(guard):
            iso._verify_token(box, guard._handle)
            package = box._query(guard._handle, 31)
            sid = LPVOID.from_buffer(package)
            guard.stdin.write(b"G" + request + b"\n")
            guard.stdin.close()
            iso._require(guard.wait(timeout=iso._TIMEOUT) == 0)
            raw = guard.stdout.read(1025)
            iso._require(len(raw) <= 1024)
            observed = json.loads(raw)
        iso._verify_stage(stage, sentinel, listeners, observed)
        state.update(profile_controls_passed=True, stage="staging")
        work = base / "runner"
        box._create_private(work, sid)
        csc._scratch(box, work / "output", sid)
        iso._require(re.fullmatch(r"NXAK\.MCP\.[0-9a-f]{32}", guard.name))
        (work / "output" / "Packages" / guard.name / "AC" / "Temp").mkdir(parents=True)
        with (work / "probe.py").open("xb") as stream:
            stream.write(_JOURNAL)
        iso._require(not os.path.lexists(work / "output" / _RECEIPT))
        state["ascii_staging"] = str(work).isascii()
        _runner(box, job, sid, root, work, state)
        state["stage"] = "postflight"
        iso._verify_stage(stage, sentinel, listeners, observed)
        iso._require((work / "probe.py").read_bytes() == _JOURNAL)
        state["journal_stage"] = _progress(work)
        with iso._local(work / "runner.log").open("rb") as stream:
            log = stream.read(1024 * 1024 + 1)
        iso._require(len(log) <= 1024 * 1024)
        count, signals = _diagnostics(work)
        state.update(scratch_logs=count, console_bytes=len(log),
                     trace_open_failed=b"NXAK776-TRACE-UNAVAILABLE" in log.splitlines(),
                     console_receipts=log.splitlines().count(b"NXAK776-EMPTY-SESSION"),
                     diagnostic_keywords=sorted(signals | _signals(log)))
        return _classify(log, state["exit_code"], state["journal_stage"])
    finally:
        guard.close()


def probe(build):
    state = dict(scope="fixed_read_only_nx_probe", status="rejected", execution_authorized=False,
                 retry_allowed=False, runner_resumed=False, runner_constraints_verified=False,
                 profile_controls_passed=False, license_settings_forwarded=False,
                 journal_stage="unobserved")
    if type(build) is not str or build not in _BUILDS:
        return dict(state, reason="unsupported_build")
    state.update(build=build, runner_sha256=_BUILDS[build][1],
                 journal_sha256=hashlib.sha256(_JOURNAL).hexdigest())
    reason = iso._runtime_problem()
    if reason:
        return dict(state, reason=reason)
    state["stage"] = "installation"
    try:
        root = _registered(build)
        state["stage"] = "controls"
        box, job = iso._module("mcp_sandbox"), iso._module("mcp_job")
        with tempfile.TemporaryDirectory(dir=iso._temp_root(box), prefix="nxak-probe-") as folder, \
                ExitStack() as stack:
            try:
                reason = _exercise(box, job, root, iso._local(Path(folder)), stack, state)
            except (OSError, ValueError, subprocess.TimeoutExpired) as exc:
                reason = "timeout" if isinstance(exc, subprocess.TimeoutExpired) else "probe_denied"
                state.update(failure=type(exc).__name__)
                if getattr(exc, "winerror", None) is not None:
                    state["winerror"] = exc.winerror
        iso._require(not os.path.lexists(folder))
        if reason == "read_only_session_observed":
            state["status"] = "observed"
        return dict(state, reason=reason, staging_removed=True)
    except Exception as exc:
        return dict(state, reason="unverified", failure=type(exc).__name__)


if __name__ == "__main__":
    report = probe(sys.argv[1] if len(sys.argv) == 2 else None)
    print(json.dumps(report, allow_nan=False))
    sys.exit(0 if report["status"] == "observed" else 2)
