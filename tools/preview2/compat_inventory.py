"""Inventory local NX installations without executing NX or reading license settings."""
import hashlib
import json
import os
from pathlib import Path
import stat
import subprocess

HERE = Path(__file__).resolve().parent
DISCOVERY = Path("tools/preview1_1/Discover-NX.ps1")
SCRIPT = (HERE if (HERE / DISCOVERY).is_file() else HERE.parents[1]) / DISCOVERY


def _discover(roots):
    powershell = Path(os.environ["SystemRoot"]) / "System32/WindowsPowerShell/v1.0/powershell.exe"
    command = """
$ErrorActionPreference='Stop'
[Console]::OutputEncoding=[Text.UTF8Encoding]::new($false)
$locations=[string[]](ConvertFrom-Json -InputObject $env:NXAK_SCAN_ROOTS)
& $env:NXAK_SCAN_PATH -Root $locations -Json
"""
    env = {k: os.environ[k] for k in (
        "SystemRoot", "WINDIR", "ProgramFiles", "ProgramW6432", "TEMP", "TMP",
        "UGII_BASE_DIR", "UGII_ROOT_DIR") if k in os.environ}
    env.update(NXAK_SCAN_PATH=str(SCRIPT), NXAK_SCAN_ROOTS=json.dumps([str(r) for r in roots]))
    response = subprocess.run([str(powershell), "-NoProfile", "-NonInteractive", "-Command", command],
                              capture_output=True, env=env, stdin=subprocess.DEVNULL, check=True,
                              timeout=25, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    report = json.loads(response.stdout.decode("utf-8-sig"))
    if report.get("schema") != 1 or type(report["installations"]) is not list:
        raise ValueError()
    return report["installations"]


def _local(path):
    if (not isinstance(path, Path) or not path.is_absolute() or str(path).startswith(("\\\\", "//"))
            or ":" in str(path)[len(path.drive):] or path.resolve(strict=True) != path
            or not path.is_dir()):
        raise ValueError()
    return path.resolve(strict=True)


def _stamp(path):
    info = path.lstat()
    if stat.S_ISLNK(info.st_mode) or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
        raise ValueError()
    return info.st_mode, info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns


def _python_files(directory):
    if not stat.S_ISDIR(_stamp(directory)[0]):
        raise ValueError()
    for item in directory.iterdir():
        if item.name == "__pycache__":
            continue
        if stat.S_ISDIR(_stamp(item)[0]):
            yield from _python_files(item)
        elif item.suffix.lower() in {".dll", ".exe", ".py", ".pyd", ".zip", "._pth", ".pth"}:
            yield item


def _files(root):
    for name in ("NXBIN", "UGII"):
        folder = root / name
        if not os.path.lexists(folder):
            continue
        if not stat.S_ISDIR(_stamp(folder)[0]):
            raise ValueError()
        for item in folder.iterdir():
            filename = item.name.lower()
            if filename == "managed":
                if not stat.S_ISDIR(_stamp(item)[0]):
                    raise ValueError()
                for dll in item.iterdir():
                    if dll.name.lower().startswith("nxopen") and dll.suffix.lower() == ".dll":
                        yield dll
            elif filename == "python":
                yield from _python_files(item)
            elif (filename in ("ugraf.exe", "run_journal.exe")
                  or (filename.startswith(("nxopen", "python", "nxpython", "libpython"))
                      and item.suffix.lower() in (".dll", ".exe", ".zip", ".pyd"))):
                yield item


def _describe(root, row):
    version = row.get("product_version") or row.get("file_version")
    exe = Path(row["executable"])
    runner = row["runner_present"]
    if (not isinstance(version, str) or not version.strip() or not version.isprintable()
            or exe not in (root / "NXBIN/ugraf.exe", root / "UGII/ugraf.exe")
            or type(runner) is not bool):
        raise ValueError()
    before = {p: _stamp(p) for p in _files(root)}
    present = any(root / name / "run_journal.exe" in before for name in ("NXBIN", "UGII"))
    if exe not in before or runner != present:
        raise ValueError()
    hashes = {}
    for path, stamp in before.items():
        if not stat.S_ISREG(stamp[0]) or path.resolve(strict=True) != path:
            raise ValueError()
        with path.open("rb") as stream:
            hashes[path.relative_to(root).as_posix()] = hashlib.file_digest(stream, "sha256").hexdigest()
    if before != {p: _stamp(p) for p in _files(root)}:
        raise ValueError()
    data = {"root": str(root), "version": version, "runner_present": runner}
    payload = json.dumps([data, row.get("file_version"), hashes], sort_keys=True, separators=(",", ":"))
    return dict(data, fingerprint=hashlib.sha256(payload.encode("ascii")).hexdigest())


def scan(roots):
    """Discover all local candidates, or require an exact match for explicit installation roots."""
    try:
        if type(roots) is not list:
            raise ValueError()
        requested = list(dict.fromkeys(_local(root) for root in roots))
        found = {}
        for row in _discover(requested):
            root = _local(Path(row["root"]))
            if root in found or (requested and root not in requested):
                raise ValueError()
            found[root] = row
        if requested and set(requested) != set(found):
            raise ValueError()
        return [_describe(root, found[root]) for root in requested or sorted(found)]
    except Exception:
        raise ValueError("invalid_nx_inventory") from None
