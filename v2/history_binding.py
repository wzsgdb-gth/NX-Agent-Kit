"""Read-only code binding for archived background claims. Never import archived code."""
import hashlib
import os
from pathlib import Path
import re
import stat


_CURRENT = Path(__file__).resolve().parents[1]
# Keep in sync with dispatch.installation(root, "background"). The NX runtime
# itself is independently bound by reconstruction of the original target.
_BOUND = (
    "v2/dispatch_receipt.py",
    "v2/solid_ops.py",
    "tools/preview1_1/Discover-NX.ps1",
    *("tools/preview2/" + name + ".py" for name in (
        "dispatch", "route_plan", "prepare", "plan", "plan_receipt", "flange_spec",
        "shaft_spec", "flange_steps", "hole_check", "engine_views", "measure_background",
        "compat_inventory", "bridge_probe", "batch_plan", "runner_path", "build", "batch", "batch_audit",
        "build_journal", "measure_journal",
    )),
)
_LIMIT = 1024 * 1024


def _stamp(path, directory):
    info = path.lstat()
    if getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
        raise ValueError()
    if directory:
        if not stat.S_ISDIR(info.st_mode):
            raise ValueError()
    elif (not stat.S_ISREG(info.st_mode) or info.st_nlink != 1
          or not 0 < info.st_size <= _LIMIT):
        raise ValueError()
    return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns


def _directory(path):
    if (not isinstance(path, Path) or not path.is_absolute()
            or str(path).startswith(("//", "\\")) or ".." in path.parts
            or ":" in str(path)[len(path.drive):]):
        raise ValueError()
    if os.name == "nt":
        import ctypes
        if ctypes.windll.kernel32.GetDriveTypeW(path.anchor) not in (2, 3, 5, 6):
            raise ValueError()
    for parent in (*reversed(path.parents), path):
        _stamp(parent, True)
    if path.resolve(strict=True) != path:
        raise ValueError()


def _bytes(path, seen):
    stamp = _stamp(path, False)
    with path.open("rb") as stream:
        if not os.path.samestat(os.fstat(stream.fileno()), path.lstat()):
            raise ValueError()
        data = stream.read(_LIMIT + 1)
    if len(data) != stamp[2] or _stamp(path, False) != stamp:
        raise ValueError()
    seen.append((path, stamp))
    return data


def compatible(package_root: Path, code: dict) -> bool:
    """Bind both historical claim hashes. Only the model.py entry point may differ."""
    try:
        if (type(code) is not dict or set(code) != {"model.py", "dispatch_receipt.py"}
                or any(type(v) is not str or not re.fullmatch("[0-9a-f]{64}", v)
                       for v in code.values())):
            return False
        folders = {Path(name).parent for name in _BOUND}
        for root in (package_root, _CURRENT):
            _directory(root)
            for folder in folders:
                _directory(root / folder)
        seen = []
        for name in ("v2/model.py", *_BOUND):
            old = _bytes(package_root / name, seen)
            if name.startswith("v2/") and Path(name).name in code:
                if hashlib.sha256(old).hexdigest() != code[Path(name).name]:
                    return False
            if name != "v2/model.py" and old != _bytes(_CURRENT / name, seen):
                return False
        return all(_stamp(path, False) == stamp for path, stamp in seen)
    except (OSError, ValueError, TypeError, RuntimeError, OverflowError):
        return False
