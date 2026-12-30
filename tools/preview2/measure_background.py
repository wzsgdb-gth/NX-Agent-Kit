"""Inspect a trusted local PRT copy once in a separate NX session."""
import hashlib
import json
import math
import os
from pathlib import Path
import shutil
import stat
import subprocess
import tempfile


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


def _unique(pairs):
    data = dict(pairs)
    if len(data) != len(pairs):
        raise ValueError("duplicate result fields")
    return data


def _result(path):
    if _regular(path).st_size > 2048:
        raise ValueError("oversized measurement")
    with path.open("rb") as stream:
        raw = stream.read(2049)
    if len(raw) > 2048:
        raise ValueError("oversized measurement")
    data = json.loads(raw.decode("utf8"), object_pairs_hook=_unique)
    if not isinstance(data, dict) or set(data) != {"units", "solid_count", "bounds"}:
        raise ValueError("invalid measurement")
    count, bounds = data["solid_count"], data["bounds"]
    if data["units"] not in ("mm", "in") or type(count) is not int or not 0 <= count <= 10000:
        raise ValueError("invalid count or units")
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
    response = subprocess.run([str(tool), "-NoProfile", "-NonInteractive", "-Command", code],
                              env=dict(os.environ, NXAK_ENUM_DLL=str(found[0])),
                              stdin=subprocess.DEVNULL, capture_output=True, timeout=15,
                              creationflags=subprocess.CREATE_NO_WINDOW)
    values = response.stdout.split()
    if response.returncode or len(values) != 5 or not all(v.isdigit() for v in values):
        return ""
    return ",".join(v.decode("ascii") for v in values)


def _measure(root, source):
    _local(root)
    if source.suffix.casefold() != ".prt":
        raise ValueError("expected a PRT file")
    exe = root / "NXBIN/run_journal.exe"
    _local(exe)
    if not exe.is_file():
        raise ValueError("missing runner")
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
        env = dict(os.environ, UGII_BASE_DIR=str(root), UGII_ROOT_DIR=str(root / "UGII") + os.sep,
                   NXAK_MEASURE_DIGEST=original[-1], NXAK_LOAD_ENUM=load_enum(root))
        subprocess.run([str(exe), str(journal)], cwd=folder, env=env, check=True, timeout=120,
                       stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                       creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        if _snapshot(copy)[-1] != original[-1] or _snapshot(source) != original:
            raise ValueError("part changed during inspection")
        return _result(folder / "result.json")


def measure(root: Path, source: Path) -> dict:
    """Never retry failed or ambiguous jobs. Do not disclose local paths."""
    try:
        return _measure(Path(root), Path(source))
    except subprocess.TimeoutExpired:
        raise ValueError("measurement_timeout_no_retry") from None
    except subprocess.CalledProcessError:
        raise ValueError("measurement_runner_failed_no_retry") from None
    except (OSError, ValueError, RuntimeError, TypeError, OverflowError):
        raise ValueError("measurement_unverified_check_input_and_runner") from None
