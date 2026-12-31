"""Match an installed NX root to a running ugraf using process identity only."""
import json
import os
from pathlib import Path
import re
import subprocess


_QUERY = r"""
$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = [Text.UTF8Encoding]::new($false)
try {
    $instances = @(Get-Process -Name ugraf -ErrorAction Stop)
} catch {
    if ($_.FullyQualifiedErrorId -notlike 'NoProcessFoundForGivenName,*') { throw }
    $instances = @()
}
$rows = @(foreach ($p in $instances) {
    @{pid=$p.Id}
})
ConvertTo-Json -InputObject $rows -Compress
"""


def _powershell():
    if os.name != "nt":
        raise ValueError("Windows required")
    path = Path(os.environ["SystemRoot"]) / "System32/WindowsPowerShell/v1.0/powershell.exe"
    if not path.is_absolute() or path.drive.startswith("\\") or not path.is_file():
        raise ValueError("missing system PowerShell")
    return str(path)


def _unique(pairs):
    row = dict(pairs)
    if len(row) != len(pairs):
        raise ValueError("duplicate process field")
    return row


def _identity(pid):
    """Read image and creation time from the same limited-information handle."""
    if os.name != "nt" or not _pid(pid):
        raise ValueError("invalid NX process")
    import ctypes as c
    from ctypes import wintypes as w
    kernel = c.WinDLL("kernel32", use_last_error=True)
    kernel.OpenProcess.argtypes = [w.DWORD, w.BOOL, w.DWORD]
    kernel.OpenProcess.restype = w.HANDLE
    kernel.CloseHandle.argtypes = [w.HANDLE]
    kernel.QueryFullProcessImageNameW.argtypes = [w.HANDLE, w.DWORD, w.LPWSTR, c.POINTER(w.DWORD)]
    kernel.GetProcessTimes.argtypes = [w.HANDLE] + [c.POINTER(w.FILETIME)] * 4
    handle = kernel.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
    if not handle:
        raise c.WinError(c.get_last_error())
    try:
        size = w.DWORD(32768)
        path = c.create_unicode_buffer(size.value)
        created, exited, system, user = (w.FILETIME() for _ in range(4))
        if (not kernel.QueryFullProcessImageNameW(handle, 0, path, c.byref(size))
                or not kernel.GetProcessTimes(handle, c.byref(created), c.byref(exited),
                                              c.byref(system), c.byref(user))):
            raise c.WinError(c.get_last_error())
        if exited.dwHighDateTime or exited.dwLowDateTime or not path.value:
            raise ValueError("incomplete NX identity")
        ticks = (created.dwHighDateTime << 32) | created.dwLowDateTime
        # FILETIME starts in 1601. NXAK uses DateTime.UtcNow.Ticks from year 1.
        return dict(pid=pid, path=path.value, started=str(ticks + 504911232000000000))
    finally:
        kernel.CloseHandle(handle)


def _processes():
    result = subprocess.run(
        [_powershell(), "-NoProfile", "-NonInteractive", "-Command", _QUERY],
        stdin=subprocess.DEVNULL,
        capture_output=True,
        check=True,
        timeout=15,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )
    if result.stderr or len(result.stdout) > 65536:
        raise ValueError("unexpected process response")
    rows = json.loads(result.stdout.decode("utf-8-sig"), object_pairs_hook=_unique)
    if type(rows) is not list:
        raise ValueError("unexpected process response")
    return [_identity(row["pid"]) if type(row) is dict and set(row) == {"pid"} else row
            for row in rows]


def _local(value):
    if type(value) is not str:
        raise ValueError("invalid path")
    path = Path(value)
    if (not path.is_absolute() or value.startswith(("\\\\", "//"))
            or ".." in path.parts or ":" in value[len(path.drive):]
            or path.resolve(strict=True) != path):
        raise ValueError("expected a local path")
    return path


def _pid(value):
    return type(value) is int and 0 < value <= 2147483647


def select(row, pid=None, *, with_executable=False):
    """Return a PID and UTC start ticks. Never guess when selection is ambiguous."""
    try:
        if type(row) is not dict or (pid is not None and not _pid(pid)):
            raise ValueError()
        root = _local(row["root"])
        targets = set()
        for subdir in ("NXBIN", "UGII"):
            exe = root / subdir / "ugraf.exe"
            if os.path.lexists(exe):
                if not exe.is_file() or exe.resolve(strict=True) != exe:
                    raise ValueError()
                targets.add(exe)
        if not targets:
            raise ValueError()
        if "executable" in row:
            selected = _local(row["executable"])
            if selected not in targets:
                raise ValueError()
            targets = {selected}
        processes = _processes()
        if type(processes) is not list:
            raise ValueError()
        matches = []
        seen = set()
        for proc in processes:
            if type(proc) is not dict or set(proc) != {"pid", "path", "started"}:
                raise ValueError()
            key, ticks = proc["pid"], proc["started"]
            if (not _pid(key) or key in seen or type(ticks) is not str
                    or not re.fullmatch("[1-9][0-9]{0,18}", ticks)
                    or int(ticks) > 3155378975999999999):
                raise ValueError()
            seen.add(key)
            path = _local(proc["path"])
            if not path.is_file() or path.name.lower() != "ugraf.exe":
                raise ValueError()
            if path in targets and (pid is None or key == pid):
                match = {"pid": key, "started": ticks}
                if with_executable:
                    match["executable"] = str(path)
                matches.append(match)
        if not processes and pid is None:
            return None
        if len(matches) != 1:
            raise ValueError()
        return matches[0]
    except (KeyError, TypeError, ValueError, OSError, RuntimeError, subprocess.SubprocessError):
        raise ValueError("cannot identify an unambiguous NX process") from None
