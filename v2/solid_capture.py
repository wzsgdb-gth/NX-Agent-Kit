"""Capture a metric part's solid report in one isolated, read-only NX run."""
import json
import math
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
TOOLS = HERE.parent / "tools"
sys.path[:0] = [str(HERE), str(TOOLS / "preview2"), str(TOOLS / "preview7")]
import measure_background as files
import nx_process
import runner_path
import solid_values

LIMIT = 262144


def _copy(source, target):
    files._regular(source)
    with source.open("rb") as old, target.open("xb") as new:
        shutil.copyfileobj(old, new, 1024 * 1024)


def validate_inspection(report):
    """Verify both the ordinary solid report and independent UF readings."""
    if (type(report) is not dict or set(report) != {"count", "bodies"}
            or type(report["bodies"]) is not list or len(report["bodies"]) > 32):
        raise ValueError("invalid inspection")
    extra = {"bbox_mm", "uf_volume_mm3", "uf_area_mm2"}
    normal = []
    for row in report["bodies"]:
        if type(row) is not dict or not extra <= row.keys():
            raise ValueError("incomplete inspection")
        normal.append({key: value for key, value in row.items() if key not in extra})
    try:
        solid_values.validate({"count": report["count"], "bodies": normal})
        for row in report["bodies"]:
            box = row["bbox_mm"]
            if (type(box) is not list or len(box) != 6
                    or any(type(v) not in (int, float) or not math.isfinite(v) for v in box)
                    or any(box[i] >= box[i+3] or not math.isfinite(box[i+3] - box[i])
                           for i in range(3))):
                raise ValueError("invalid solid bounds")
            for field in ("volume_mm3", "area_mm2"):
                value = row["uf_" + field]
                if (type(value) not in (int, float) or not math.isfinite(value) or value <= 0
                        or not math.isclose(value, row[field], rel_tol=1e-5, abs_tol=0.0005)):
                    raise ValueError("inconsistent UF inspection")
    except OverflowError:
        raise ValueError("invalid inspection numbers") from None


def _report(path, *, inspection=False):
    before = files._regular(path)
    if before.st_size > LIMIT:
        raise ValueError("oversized report")
    with path.open("rb") as stream:
        raw = stream.read(LIMIT + 1)
    if len(raw) != before.st_size:
        raise ValueError("incomplete report")
    data = json.loads(raw.decode("utf8"), object_pairs_hook=files._unique)
    if inspection:
        validate_inspection(data)
    else:
        solid_values.validate(data)
    return data


def capture(root: Path, part: Path, *, inspection=False) -> tuple[tuple, dict]:
    """Return the original file identity and validated report. Never retry a runner."""
    try:
        if type(inspection) is not bool:
            raise ValueError("invalid inspection flag")
        files._local(root)
        if not root.is_dir() or part.suffix.lower() != ".prt":
            raise ValueError("expected a local installation and PRT")
        runner = runner_path.select(root)
        executable = files._snapshot(runner)
        identity = files._snapshot(part)
        with tempfile.TemporaryDirectory(prefix="nxak-solid-") as tmp:
            folder = Path(tmp).resolve()
            source = folder / "input.prt"
            _copy(part, source)
            copied = files._snapshot(source)
            if copied[-1] != identity[-1]:
                raise ValueError("different input copy")
            for script in (HERE / "solid_journal.py", TOOLS / "preview2/measure_journal.py",
                           TOOLS / "preview7/solid_probe.py"):
                _copy(script, folder / script.name)
            env = nx_process.environment(root, folder)
            env.pop("NXAK_INSPECTION", None)
            if inspection:
                env["NXAK_INSPECTION"] = "1"
            env.update(NXAK_LOAD_ENUM=files.load_enum(root), NXAK_PRT_HASH=identity[-1])
            if (runner_path.select(root) != runner or files._snapshot(runner) != executable
                    or files._snapshot(part) != identity):
                raise ValueError("inputs changed before launch")
            subprocess.run(
                [str(runner), str(folder / "solid_journal.py")], cwd=folder, env=env,
                timeout=120, check=True, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
            report = _report(folder / "result.json", inspection=inspection)
            if (runner_path.select(root) != runner or files._snapshot(runner) != executable
                    or files._snapshot(source) != copied
                    or files._snapshot(part) != identity):
                raise ValueError("inputs changed during capture")
            return identity, report
    except subprocess.TimeoutExpired:
        raise ValueError("solid_capture_timeout_no_retry") from None
    except (OSError, subprocess.SubprocessError, AttributeError, RuntimeError, KeyError,
            TypeError, OverflowError, ValueError):
        raise ValueError("solid_capture_unverified") from None
