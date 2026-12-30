"""Select a journal runner inside one local NX installation without launching it."""
import os
from pathlib import Path
import stat


def _entry(path, *, directory, optional=False):
    try:
        info = path.lstat()
    except FileNotFoundError:
        if optional:
            return False
        raise
    if getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
        raise ValueError()
    if directory:
        if not stat.S_ISDIR(info.st_mode):
            raise ValueError()
    elif not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
        raise ValueError()
    return True


def select(root: Path) -> Path:
    """Prefer NXBIN. Fall back to UGII only for a missing directory or file."""
    try:
        if (not isinstance(root, Path) or not root.is_absolute()
                or str(root).startswith(("//", chr(92))) or ":" in str(root)[len(root.drive):]
                or any(p == ".." or p.endswith((" ", ".")) for p in root.parts[1:])):
            raise ValueError()
        if os.name == "nt":
            import ctypes
            if ctypes.windll.kernel32.GetDriveTypeW(root.anchor) not in (2, 3, 5, 6):
                raise ValueError()
        for parent in (*reversed(root.parents), root):
            _entry(parent, directory=True)
        for name in ("NXBIN", "UGII"):
            folder = root / name
            runner = folder / "run_journal.exe"
            if not _entry(folder, directory=True, optional=True):
                continue
            if not _entry(runner, directory=False, optional=True):
                continue
            if runner.resolve(strict=True) != runner:
                raise ValueError()
            return runner
    except (OSError, RuntimeError, ValueError):
        pass
    raise ValueError("check_runner_path")
