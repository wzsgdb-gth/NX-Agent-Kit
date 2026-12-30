"""Bounded local discovery of candidate directories. No binaries are loaded."""
import json
import math
import os
from pathlib import Path
import stat


_LIMIT = 32768


def _check(info):
    if stat.S_ISLNK(info.st_mode) or (
        getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
    ):
        raise ValueError("redirected entry")
    return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns


def _local(store):
    if (
        not isinstance(store, Path)
        or not store.is_absolute()
        or str(store).startswith(("//", "\\"))
        or ".." in store.parts
        or ":" in str(store)[len(store.drive):]
    ):
        raise ValueError("expected absolute local directory")
    if os.name == "nt":
        import ctypes

        if ctypes.windll.kernel32.GetDriveTypeW(store.anchor) not in (2, 3, 5, 6):
            raise ValueError("local drive required")
    for folder in (*reversed(store.parents), store):
        info = folder.lstat()
        stamp = _check(info)
        if not stat.S_ISDIR(info.st_mode):
            raise ValueError("expected directory")
    return stamp


def _unique(items):
    obj = dict(items)
    if len(obj) != len(items):
        raise ValueError("duplicate marker field")
    return obj


def _finite(value):
    number = float(value)
    if not math.isfinite(number):
        raise ValueError("nonfinite marker value")
    return number


def _marked(folder):
    path = folder / "candidate.json"
    try:
        info = path.lstat()
    except FileNotFoundError:
        return False
    stamp = _check(info)
    if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or not 0 < info.st_size <= _LIMIT:
        raise ValueError("invalid candidate marker")
    with path.open("rb") as stream:
        if _check(os.fstat(stream.fileno())) != stamp:
            raise ValueError("marker changed before read")
        data = stream.read(_LIMIT + 1)
    after = path.lstat()
    if len(data) != info.st_size or _check(after) != stamp or after.st_nlink != 1:
        raise ValueError("marker changed while reading")
    obj = json.loads(
        data.decode("utf-8-sig"), object_pairs_hook=_unique, parse_float=_finite, parse_constant=_finite
    )
    if not isinstance(obj, dict):
        raise ValueError("expected candidate object")
    return True


def discover(store: Path) -> list[Path]:
    """Return direct marked children only. The caller must still verify each candidate."""
    try:
        before = _local(store)
        found = []
        with os.scandir(store) as entries:
            for count, entry in enumerate(entries, 1):
                if count > 256:
                    raise ValueError("store too large")
                folder = store / entry.name
                info = folder.lstat()
                stamp = _check(info)
                if not stat.S_ISDIR(info.st_mode):
                    continue
                if _marked(folder):
                    found.append(folder)
                    if len(found) > 32:
                        raise ValueError("too many candidates")
                if _check(folder.lstat()) != stamp:
                    raise ValueError("candidate directory changed")
        if _local(store) != before:
            raise ValueError("candidate store changed")
        return sorted(found)
    except (OSError, ValueError, RuntimeError, OverflowError):
        raise ValueError("invalid or unstable local candidate store") from None
