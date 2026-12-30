"""Stable identity of a stamped read-only bridge's toolchain and source bytes."""

import hashlib
import json
import os
from pathlib import Path
import stat


_PROBE = Path(__file__).absolute().parents[2] / "tools/preview2/bridge_probe.py"
_NAMES = ("ugraf.exe", "csc.exe", "NXOpen.dll", "NXOpen.Utilities.dll", "Bridge.cs", "NxPlugin.cs")


def _system_compiler(path):
    # Windows services its .NET Framework compiler using WinSxS hard links.
    root = os.environ.get("SystemRoot")
    return bool(os.name == "nt" and root and
                path == Path(root) / "Microsoft.NET/Framework64/v4.0.30319/csc.exe")


def _stamp(path):
    if (not path.is_absolute() or ".." in path.parts or str(path).startswith(("//", "\\\\"))
            or ":" in str(path)[len(path.drive):]):
        raise ValueError("expected an absolute local input")
    for parent in reversed(path.parents):
        info = parent.lstat()
        if (not stat.S_ISDIR(info.st_mode)
                or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT):
            raise ValueError("redirected input directory")
    info = path.lstat()
    if (not stat.S_ISREG(info.st_mode) or info.st_size <= 0
            or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
            or (info.st_nlink != 1 and not _system_compiler(path))
            or path.resolve(strict=True) != path):
        raise ValueError("invalid build input")
    return (info.st_dev, info.st_ino, info.st_size, info.st_nlink,
            info.st_mtime_ns, info.st_ctime_ns, info.st_mode)


def _digest(path, stamp):
    with path.open("rb") as stream:
        info = os.fstat(stream.fileno())
        # Compare timestamps across path observations only. Windows may expose
        # different timestamp precision through an open file handle.
        if (info.st_dev, info.st_ino, info.st_size, info.st_nlink) != stamp[:4]:
            raise ValueError("build input changed")
        return hashlib.file_digest(stream, "sha256").hexdigest()


def identity(files):
    """Bind the installation by location and content, and the package by content."""
    if (type(files) not in (tuple, list) or len(files) != len(_NAMES)
            or any(not isinstance(p, Path) for p in files)):
        raise ValueError("expected six ordered build inputs")
    paths = (*files, _PROBE)
    if (tuple(p.name.lower() for p in paths[:-1]) != tuple(n.lower() for n in _NAMES)
            or paths[2].parent != paths[3].parent or paths[4].parent != paths[5].parent):
        raise ValueError("unexpected build input order or location")
    try:
        before = [_stamp(path) for path in paths]
        if len({s[:2] for s in before}) != len(paths):
            raise ValueError("duplicate build input")
        rows = []
        for i, (path, stamp) in enumerate(zip(paths, before)):
            key = os.path.normcase(str(path)) if i < 4 else path.name
            rows.append([key, _digest(path, stamp)])
        if [_stamp(path) for path in paths] != before:
            raise ValueError("build inputs changed during hashing")
        raw = json.dumps(["nxak.readonly.stamped/1", rows], separators=(",", ":")).encode()
        return hashlib.sha256(raw).hexdigest()
    except (OSError, RuntimeError) as exc:
        raise ValueError("cannot verify build inputs") from exc
