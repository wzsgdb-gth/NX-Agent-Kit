"""Inspect a trusted local PRT copy once in a separate NX session."""
from contextlib import contextmanager
from contextvars import ContextVar
import hashlib
import json
import math
import os
from pathlib import Path
import shutil
import stat
import subprocess
import sys
import tempfile

if __package__:
    from . import runner_path
else:
    import runner_path


# Both the source tree and the flattened standalone preview ship the same helper.
_here = Path(__file__).resolve().parent
_library = _here / "v2" if (_here / "v2").is_dir() else _here.parents[1] / "v2"
sys.path[:0] = [str(_library), str(_here)]
try:
    import nx_process
finally:
    del sys.path[:2]


# Each nested phase inherits the approved executable without changing the
# public launch/reopen APIs or sharing state between simultaneous jobs.
_PIN = ContextVar("nxak_runner_pin", default=None)


def _local(path):
    if (not path.is_absolute() or path.drive.startswith("\\\\")
            or ":" in str(path)[len(path.drive):] or path.resolve(strict=True) != path):
        raise ValueError("expected an absolute non-redirected local path")


def _regular(path):
    _local(path)
    info = path.lstat()
    if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or info.st_size == 0:
        raise ValueError("expected one nonempty regular file")
    return info


def _snapshot(path):
    info = _regular(path)
    with path.open("rb") as stream:
        digest = hashlib.file_digest(stream, "sha256").hexdigest()
    after = _regular(path)
    if (not os.path.samestat(info, after) or info.st_size != after.st_size
            or info.st_mtime_ns != after.st_mtime_ns):
        raise ValueError("part changed while reading")
    return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, digest


def _runner_stamp(root):
    path = runner_path.select(root)
    current = path, _snapshot(path)
    expected = _PIN.get()
    if expected is not None and current != expected:
        raise ValueError("runner changed")
    return current


@contextmanager
def pinned_runner(root, expected=None):
    current = _runner_stamp(root)
    if expected is not None and current != expected:
        raise ValueError("runner changed")
    token = _PIN.set(current)
    try:
        yield current
    finally:
        _PIN.reset(token)


def _unique(pairs):
    data = dict(pairs)
    if len(data) != len(pairs):
        raise ValueError("duplicate result fields")
    return data


def _result(path, *, mode="bounds"):
    limit = 2048 if mode == "bounds" else 8192
    if _regular(path).st_size > limit:
        raise ValueError("oversized measurement")
    with path.open("rb") as stream:
        raw = stream.read(limit + 1)
    if len(raw) > limit:
        raise ValueError("oversized measurement")
    data = json.loads(raw.decode("utf8"), object_pairs_hook=_unique)
    fields = {"units", "solid_count", "bounds"}
    if mode != "bounds":
        fields.update(("volume_mm3", "face_count", "cylinders"))
    if not isinstance(data, dict) or set(data) != fields:
        raise ValueError("invalid measurement")
    count, bounds = data["solid_count"], data["bounds"]
    if data["units"] not in ("mm", "in") or type(count) is not int or not 0 <= count <= 10000:
        raise ValueError("invalid count or units")
    if mode != "bounds":
        volume, faces = data["volume_mm3"], data["face_count"]
        if (data["units"] != "mm" or count != 1
                or type(volume) not in (int, float) or not math.isfinite(volume) or volume <= 0
                or type(faces) is not int):
            raise ValueError("invalid reopened solid")
        rows = data["cylinders"]
        if not isinstance(rows, list):
            raise ValueError("invalid cylinder data")
        if mode == "shaft":
            if not 2 <= len(rows) <= 8 or faces != 2 * len(rows) + 1:
                raise ValueError("invalid shaft face count")
        elif not 6 <= faces <= 36 or len(rows) != faces - 2:
            raise ValueError("invalid flange face count")
        for row in rows:
            if (not isinstance(row, list) or len(row) != 6
                    or any(type(v) not in (int, float) or not math.isfinite(v) for v in row[:5])
                    or row[2] <= 0 or row[3] >= row[4]
                    or type(row[5]) is not int or row[5] not in (-1, 1)):
                raise ValueError("invalid cylinder measurement")
        if sum(row[5] == 1 for row in rows) != (len(rows) if mode == "shaft" else 1):
            raise ValueError("invalid outer cylinder count")
    if count == 0 and bounds is None:
        return data
    if (not count or not isinstance(bounds, list) or len(bounds) != 6
            or any(type(v) not in (int, float) or not math.isfinite(v) for v in bounds)
            or any(bounds[i] >= bounds[i+3] or not math.isfinite(bounds[i+3] - bounds[i])
                   for i in range(3))):
        raise ValueError("invalid solid bounds")
    return data


def load_enum(root):
    """Read this installation's NXOpen enum when Python omits its reserved None name."""
    managed = [root / folder / "managed/NXOpen.dll" for folder in ("NXBIN", "UGII")]
    found = [path for path in managed if path.is_file()]
    if len(found) != 1:
        return ""
    _local(found[0])
    tool = Path(os.environ["SystemRoot"]) / "System32/WindowsPowerShell/v1.0/powershell.exe"
    code = """
$ErrorActionPreference='Stop'
$a=[Reflection.Assembly]::LoadFrom($env:NXAK_ENUM_DLL)
$t=$a.GetType('NXOpen.LoadOptions+LoadComponents')
foreach ($n in 'None','All','LastSet','LastFilter','SpecifyFilter') {
    [int][Enum]::Parse($t,$n)
}
"""
    with tempfile.TemporaryDirectory(prefix="nxak-enum-") as tmp:
        folder = Path(tmp).resolve()
        env = nx_process.environment(root, folder)
        env["NXAK_ENUM_DLL"] = str(found[0])
        response = subprocess.run(
            [str(tool), "-NoProfile", "-NonInteractive", "-Command", code],
            env=env, cwd=folder, stdin=subprocess.DEVNULL, capture_output=True, timeout=15,
            creationflags=subprocess.CREATE_NO_WINDOW)
    values = response.stdout.split()
    if response.returncode or len(values) != 5 or not all(v.isdigit() for v in values):
        return ""
    return ",".join(v.decode("ascii") for v in values)


def _measure(root, source, *, mode):
    _local(root)
    if source.suffix.casefold() != ".prt":
        raise ValueError("expected a PRT file")
    pinned = _runner_stamp(root)
    exe, _ = pinned
    original = _snapshot(source)
    with tempfile.TemporaryDirectory(prefix="nxak-measure-") as tmp:
        folder = Path(tmp).resolve()
        copy = folder / "input.prt"
        journal = folder / "measure_journal.py"
        with source.open("rb") as src, copy.open("xb") as dst:
            shutil.copyfileobj(src, dst, 1024 * 1024)
        if _snapshot(copy)[-1] != original[-1]:
            raise ValueError("source changed before launch")
        script = Path(__file__).resolve().with_name(journal.name)
        _regular(script)
        journal.write_bytes(script.read_bytes())
        env = nx_process.environment(root, folder)
        env.update(NXAK_MEASURE_MODE=mode, NXAK_MEASURE_DIGEST=original[-1],
                   NXAK_LOAD_ENUM=load_enum(root))
        if _runner_stamp(root) != pinned:
            raise ValueError("runner changed before inspection")
        subprocess.run([str(exe), str(journal)], cwd=folder, env=env, check=True, timeout=120,
                       stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                       creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        if _runner_stamp(root) != pinned:
            raise ValueError("runner changed during inspection")
        if _snapshot(copy)[-1] != original[-1] or _snapshot(source) != original:
            raise ValueError("part changed during inspection")
        return _result(folder / "result.json", mode=mode)


def _inspect(root, source, *, mode):
    """Never retry failed or ambiguous jobs. Do not disclose local paths."""
    try:
        return _measure(Path(root), Path(source), mode=mode)
    except subprocess.TimeoutExpired:
        raise ValueError("measurement_timeout_no_retry") from None
    except subprocess.CalledProcessError:
        raise ValueError("measurement_runner_failed_no_retry") from None
    except (OSError, ValueError, RuntimeError, TypeError, OverflowError):
        raise ValueError("measurement_unverified_check_input_and_runner") from None


def measure(root: Path, source: Path) -> dict:
    """Return original unit, solid count and combined bounds."""
    return _inspect(root, source, mode="bounds")


def reopen(root: Path, source: Path, *, shaft=False) -> dict:
    """Read one metric flange or stepped shaft copy. Caller must compare against the requested plan."""
    return _inspect(root, source, mode="shaft" if shaft else "flange")
