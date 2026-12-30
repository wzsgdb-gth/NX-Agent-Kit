"""Capture a metric part's solid report in one isolated, read-only NX run."""
import json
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


def _report(path):
    before = files._regular(path)
    if before.st_size > LIMIT:
        raise ValueError("oversized report")
    with path.open("rb") as stream:
        raw = stream.read(LIMIT + 1)
    if len(raw) != before.st_size:
        raise ValueError("incomplete report")
    data = json.loads(raw.decode("utf8"), object_pairs_hook=files._unique)
    solid_values.validate(data)
    return data


def capture(root: Path, part: Path) -> tuple[tuple, dict]:
    """Return the original file identity and validated report. Never retry a runner."""
    try:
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
            env.update(NXAK_LOAD_ENUM=files.load_enum(root), NXAK_PRT_HASH=identity[-1])
            if (runner_path.select(root) != runner or files._snapshot(runner) != executable
                    or files._snapshot(part) != identity):
                raise ValueError("inputs changed before launch")
            subprocess.run(
                [str(runner), str(folder / "solid_journal.py")], cwd=folder, env=env,
                timeout=120, check=True, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
            report = _report(folder / "result.json")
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
