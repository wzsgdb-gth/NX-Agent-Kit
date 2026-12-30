"""Read an immutable metric part snapshot and answer nx_measure requests."""
import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
SHARED = HERE if (HERE / "measure_background.py").is_file() else HERE.parent / "preview2"
sys.path.insert(0, str(SHARED))
sys.path.insert(0, str(HERE if (HERE / "journal_env.py").is_file() else HERE.parents[1] / "src"))
from journal_env import journal_environment
import runner_path
from measure_background import _local, _regular, _snapshot, _unique, load_enum

if __package__:
    from .solid_values import FIELDS, _finite, select, validate
else:
    sys.path.insert(0, str(HERE))
    from solid_values import FIELDS, _finite, select, validate


def compare(report, legacy):
    expected = select(report, {})
    if not isinstance(legacy, dict) or set(expected) != set(legacy):
        raise ValueError("different legacy fields")
    validate({key: legacy[key] for key in ("bodies", "count")})
    if expected["bodies"] != legacy["bodies"]:
        raise ValueError("different body properties")
    if "total" in expected:
        for key, precision in FIELDS.items():
            actual = legacy["total"][key]
            if (not _finite(actual)
                    or abs(expected["total"][key] - actual) > 10 ** -precision):
                raise ValueError("different totals")


def capture(root, part, *, baseline=False, fixture=None):
    _local(root)
    exe = runner_path.select(root)
    _local(exe)
    if not exe.is_file() or part.suffix.lower() != ".prt":
        raise ValueError("select an NX installation and PRT")
    stamp = _snapshot(exe)
    identity = _snapshot(part)
    with tempfile.TemporaryDirectory(prefix="nxak-read-") as tmp:
        folder = Path(tmp).resolve()
        target = folder / "input.prt"
        shutil.copyfile(part, target)
        if _snapshot(target)[-1] != identity[-1]:
            raise ValueError("copy mismatch")
        scripts = [SHARED / "measure_journal.py", HERE / "solid_probe.py", HERE / "read_solids.py"]
        if baseline:
            scripts.append(HERE / "reference_probe.py")
        if fixture is not None:
            scripts.append(HERE / "shape_probe.py")
        for script in scripts:
            _regular(script)
            shutil.copyfile(script, folder / script.name)
        env = dict(journal_environment(folder), UGII_BASE_DIR=str(root), UGII_ROOT_DIR=str(root / "UGII") + os.sep,
                   NXAK_LOAD_ENUM=load_enum(root), NXAK_PRT_HASH=identity[-1],
                   NXAK_VERIFY_SHAPE="1" if fixture is not None else "0",
                   NXAK_COMPARE_V1="1" if baseline else "0")
        if baseline:
            env.setdefault("NXAK_V1_ROOT", str(HERE.parents[1]))
        if runner_path.select(root) != exe or _snapshot(exe) != stamp:
            raise ValueError("runner changed")
        subprocess.run([str(exe), str(folder / "read_solids.py")], cwd=folder, env=env,
                       check=True, timeout=120, stdin=subprocess.DEVNULL,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                       creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        path = folder / "result.json"
        if (_regular(path).st_size > 262144 or _snapshot(target)[-1] != identity[-1]
                or _snapshot(part) != identity or runner_path.select(root) != exe or _snapshot(exe) != stamp):
            raise ValueError("part or result changed")
        data = json.loads(path.read_bytes(), object_pairs_hook=_unique)
        geometry = data.pop("geometry") if fixture is not None else None
        if set(data) != ({"v1", "v2"} if baseline else {"v2"}):
            raise ValueError("unexpected result")
        validate(data["v2"])
        if fixture is not None:
            if fixture in ("plate", "extrude", "revolve", "arc_extrude"):
                import profile_checks as shape_checks
            else:
                import shape_checks
            body, = data["v2"]["bodies"]
            shape_checks.verify(fixture, geometry, body)
            return identity, {"body": body, "geometry": geometry}
        if baseline:
            compare(data["v2"], data["v1"])
        return identity, data["v2"]


def main():
    parser = argparse.ArgumentParser(allow_abbrev=False)
    parser.add_argument("--root", required=True, type=Path)
    parser.add_argument("--part", required=True, type=Path)
    parser.add_argument("--compare-v1", action="store_true")
    args = parser.parse_args()
    try:
        identity, report = capture(args.root, args.part, baseline=args.compare_v1)
        print(json.dumps(dict(sha256=identity[-1], compared=args.compare_v1,
                              result=select(report, {})), allow_nan=False))
        return 0
    except Exception as exc:
        print(json.dumps({"error": type(exc).__name__, "retry_allowed": False}))
        return 2


if __name__ == "__main__":
    sys.exit(main())
