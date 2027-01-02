# SPDX-License-Identifier: LicenseRef-NXAK-Personal-1.1
"""Diagnostic only: pinned .NET Framework csc, one disposable AppContainer.

The sole compiler input is one UTF-8 source unit on stdin. Never load or run
the output. Optional local NXOpen assemblies are read as compile references
only after checking a complete, known metadata set. No site packages needed.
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

import dc_mcp
import journal_compile776 as py
import journal_isolation776 as iso
import journal_review776 as review


_FRAMEWORK = {
    "csc.exe": "aae1db57f898ca8bda18590c56f86ced6d0ead80c22033b76fdfe9119706f116",
    "csc.exe.config": "2d4610ade011e530d817dd3ba4fc787e5dc0c2297cc520c30a643b8fb13f9093",
    "mscorlib.dll": "cbba0b14d43901ff3d92cc44efe6a79149bfcaa3006c08ca05e186b2a75b54b5",
    "System.dll": "af12577769e3b0c94fc8e4715cdfd21cbcf0f665bf63489f81e5a0934c94c7e4",
}
_REFERENCES = ("NXOpen.dll", "NXOpen.UF.dll", "NXOpen.Utilities.dll")
_NX = {
    "1872.1500": (
        "e1acd420126b17b774349c3a3f2fbebbc95245efd9f9db2ba1b3714adfb86e99",
        "55bb265d1fc6536d0c0a9699b5d533eae36e39366f33f9d8827aa33a54a5b441",
        "02b47ec40793fb7298b83e34917c885da1f7754313270bca2c541ac8822917d5"),
    "2612.1700": (
        "9378bc734c8807d5ef3b8b83247e94b08f853faeb27be232fbb25c39a59070cc",
        "61357c11251645bef819f0592f98563ec74382e6b3847b3aa51393545dd4dcb7",
        "fd2fb6115904c5a0c3546f84fe538a25f7014b92840eb1620215ceaad51bee81"),
}


def _read(path):
    info = iso._local(path).stat()
    iso._require(stat.S_ISREG(info.st_mode) and 0 < info.st_size <= 128 * 1024 * 1024)
    with path.open("rb") as stream:
        data = stream.read(info.st_size + 1)
    iso._require(len(data) == info.st_size)
    return data


def _framework(box):
    system = c.create_unicode_buffer(512)
    get_system = box._api(box._kernel, "GetSystemWindowsDirectoryW", DWORD, c.c_wchar_p, DWORD)
    iso._require(0 < get_system(system, len(system)) < len(system))
    folder = Path(system.value) / "Microsoft.NET" / "Framework64" / "v4.0.30319"
    for name, checksum in _FRAMEWORK.items():
        iso._require(hashlib.sha256(_read(folder / name)).hexdigest() == checksum)
    return folder


def installation(root):
    path = Path(root)
    iso._require(path.is_absolute() and re.fullmatch(r"[A-Za-z]:", path.drive)
                 and all(":" not in item and item.rstrip(". ") == item for item in path.parts[1:]))
    drive_type = c.WinDLL("kernel32", winmode=0x800).GetDriveTypeW
    drive_type.restype, drive_type.argtypes = DWORD, [c.c_wchar_p]
    iso._require(drive_type(path.anchor) == 3)
    folder = iso._local(path) / "NXBIN"
    builds = [dc_mcp._build(dc_mcp._local(folder / name, directory=False))
              for name in ("ugraf.exe", "run_journal.exe")]
    for version in _NX:
        if builds == [version + ".0.0"] * 2:
            return path, version
    raise ValueError("unknown or inconsistent installation")


def _references(root):
    if root is None:
        return None, {}
    path, version = installation(root)
    directory = path / "NXBIN" / "managed"
    data = {name: _read(directory / name) for name in _REFERENCES}
    hashes = tuple(hashlib.sha256(raw).hexdigest() for raw in data.values())
    iso._require(hashes == _NX[version])
    return version, data


def _review(raw):
    text = raw.decode("utf-8").removeprefix("\ufeff")
    # No directives, response files, signing metadata or language extensions.
    # Conservative rejection applies even to text inside comments/literals.
    iso._require(not re.search(r"#|\[\s*(?:assembly|module)\s*:|\\[uU]|[\x00-\x08\x0b\x0c\x0e-\x1f]", text))
    report = review.review("csharp", text)
    iso._require(not report["truncated"] and report["status"] in ("no_findings", "findings"))
    iso._require(all(item["code"] == "nx_session_effect" for item in report["findings"]))


def _scratch(box, folder, sid):
    # Protected DACL and a low-integrity label on this new directory only.
    user = box._query(-1, 1)
    owner = box._sid_string(LPVOID.from_buffer(user))
    package = box._sid_string(sid)
    sddl = f"D:P(A;OICI;FA;;;{owner})(A;OICI;0x1301bf;;;{package})S:(ML;OICI;NW;;;LW)"
    desc = LPVOID()
    box._check(box._from_sddl(sddl, 1, c.byref(desc), None))
    try:
        attrs = box._SecurityAttributes(c.sizeof(box._SecurityAttributes), desc, False)
        box._check(box._mkdir(str(folder), c.byref(attrs)))
    finally:
        box._free(desc)


def _arguments(folder, with_nx):
    # /target:module produces no runnable assembly, avoids CVTRES child
    # processes and preserves the single-process Job restriction.
    refs = [str(folder / name) for name in ("mscorlib.dll", "System.dll")]
    if with_nx:
        refs.extend(_REFERENCES)
    return [str(folder / "csc.exe"), "/noconfig", "/nologo", "/target:module",
            "/unsafe-", "/checked+", "/debug-", "/warn:0", "/utf8output", "/nostdlib+",
            "/codepage:65001", "/out:output\\check.netmodule",
            *("/reference:" + ref for ref in refs), "candidate.cs"]


def _compile(box, job, sid, framework, work, with_nx):
    import msvcrt
    args = _arguments(framework, with_nx)
    env = {name: str(work / "output") for name in
           ("TMP", "TEMP", "TMPDIR", "HOME", "USERPROFILE", "LOCALAPPDATA", "APPDATA")}
    env["SYSTEMROOT"] = str(framework.parents[2])
    block = c.create_unicode_buffer("".join(f"{k}={v}\0" for k, v in sorted(env.items())))
    cmd = c.create_unicode_buffer(subprocess.list2cmdline(args))
    with ExitStack() as stack:
        null = stack.enter_context(open(os.devnull, "rb"))
        output = stack.enter_context((work / "compiler.log").open("xb"))
        handles = [msvcrt.get_osfhandle(stream.fileno()) for stream in (null, output)]
        for handle in handles:
            os.set_handle_inheritable(handle, True)
        attrs, keepalive = box._attributes(stack, sid, handles)
        spec = box._Startup()
        spec.cb = c.sizeof(spec)
        spec.stdin, spec.stdout, spec.stderr = handles[0], handles[1], handles[1]
        spec.flags = 0x100
        spec.attributes = c.addressof(attrs)
        info = box._Info()
        # Extended startup, no window, Unicode environment, suspended.
        box._check(box._spawn(args[0], cmd, None, None, True, 0x08080404, block, str(work),
                              c.byref(spec), c.byref(info)))
        stack.callback(box._winapi.CloseHandle, info.thread)
        proc = box._Process(info, null, output, args)
        stack.callback(proc.close)
        with job.limits(proc):
            box._verify(proc._handle, sid)
            iso._verify_token(box, proc._handle)
            iso._require(box._resume(info.thread) == 1)
            return proc.wait(timeout=iso._TIMEOUT)


def _diagnostics(exit_code, folder):
    # Whitelist numeric diagnostics. Never relay compiler messages or filenames.
    log = iso._local(folder / "compiler.log")
    iso._require(log.stat().st_size <= 262144)
    with log.open("rb") as stream:
        text = stream.read(262145)
    iso._require(len(text) <= 262144)
    output = folder / "output" / "check.netmodule"
    if exit_code == 0:
        info = iso._local(output).stat()
        iso._require(not text.strip() and info.st_nlink == 1 and stat.S_ISREG(info.st_mode))
        iso._require(0 < info.st_size <= 8 * 1024 * 1024)
        return dict(status="compile_valid")
    iso._require(exit_code == 1 and not os.path.lexists(output))
    matches = re.findall(rb"(?im)^(?:[^\r\n]*[\\/])?candidate\.cs\(([0-9]{1,6}),([0-9]{1,6})\):[^:\r\n]*\bCS([0-9]{4}):", text)
    iso._require(matches)
    diagnostics = [dict(code="CS" + code.decode("ascii"), line=int(line), column=int(col))
                   for line, col, code in matches[:12]]
    return dict(status="compile_error", diagnostics=diagnostics)


def _checked_compile(box, job, framework, base, stack, raw, refs):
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
            raw_observed = guard.stdout.read(1025)
            iso._require(len(raw_observed) <= 1024)
            observed = json.loads(raw_observed)
        # Keep the profile alive until the compiler, under this same SID, is gone.
        iso._verify_stage(stage, sentinel, listeners, observed)
        work = base / "review"
        box._create_private(work, sid)
        _scratch(box, work / "output", sid)
        # AppContainer relocates TEMP below LOCALAPPDATA using its package identity.
        iso._require(re.fullmatch(r"NXAK\.MCP\.[0-9a-f]{32}", guard.name))
        (work / "output" / "Packages" / guard.name / "AC" / "Temp").mkdir(parents=True)
        for name, content in refs.items():
            with (work / name).open("xb") as stream:
                stream.write(content)
        with (work / "candidate.cs").open("xb") as stream:
            stream.write(raw)
        code = _compile(box, job, sid, framework, work, bool(refs))
        iso._verify_stage(stage, sentinel, listeners, observed)
        iso._require((work / "candidate.cs").read_bytes() == raw)
        return _diagnostics(code, work)
    finally:
        guard.close()


def diagnose(source, *, nx_root=None):
    result = dict(scope="framework64_csc_compile_only", status="rejected", source_executed=False,
                  execution_authorized=False, nx_started=False, retry_allowed=False)
    raw = py._source(source)
    if raw is None:
        return dict(result, reason="expected_nonempty_utf8_up_to_65536_bytes")
    result.update(source_sha256=hashlib.sha256(raw).hexdigest(), byte_count=len(raw))
    problem = iso._runtime_problem()
    if problem:
        return dict(result, reason=problem)
    phase = "source_review"
    try:
        _review(raw)
        phase = "compiler_or_references_unverified"
        box, job = iso._module("mcp_sandbox"), iso._module("mcp_job")
        framework = _framework(box)
        version, refs = _references(nx_root)
        phase = "staging"
        with tempfile.TemporaryDirectory(dir=iso._temp_root(box), prefix="nxak-csc-") as folder, \
                ExitStack() as stack:
            phase = "worker_or_controls_failed"
            checked = _checked_compile(box, job, framework, iso._local(Path(folder)), stack, raw, refs)
            phase = "cleanup"
        iso._require(not os.path.lexists(folder))
        return dict(result, **checked, cleanup_verified=True, worker_checks_passed=True,
                    reference_build=version)
    except Exception:
        return dict(result, reason=phase)


if __name__ == "__main__":
    valid = len(sys.argv) == 1 or (len(sys.argv) == 3 and sys.argv[1] == "--nx-root")
    answer = diagnose(sys.stdin.buffer.read(py.LIMIT + 1) if valid else None,
                      nx_root=sys.argv[2] if valid and len(sys.argv) == 3 else None)
    print(json.dumps(answer, allow_nan=False))
    sys.exit({"compile_valid": 0, "compile_error": 1}.get(answer["status"], 2))
