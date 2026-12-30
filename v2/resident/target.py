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
    $path = $p.Path
    $time = $p.StartTime
    if (-not $path -or -not $time) { throw 'Incomplete process identity' }
    @{pid=$p.Id; path=$path; started=[string]$time.ToUniversalTime().Ticks}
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
    return json.loads(result.stdout.decode("utf-8-sig"), object_pairs_hook=_unique)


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
