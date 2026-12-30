"""Read an immutable metric part snapshot and answer nx_measure requests."""
import argparse
import json
import math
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
from measure_background import _local, _regular, _snapshot, _unique, load_enum

FIELDS = {"volume_mm3": 3, "area_mm2": 3, "mass_kg": 6}


def validate(report):
    if (type(report) is not dict or set(report) != {"count", "bodies"}
            or type(report["bodies"]) is not list or type(report["count"]) is not int
            or not 0 <= report["count"] == len(report["bodies"]) <= 32):
        raise ValueError("invalid body count")
    seen = set()
    for body in report["bodies"]:
        if (type(body) is not dict or set(body) != {"tag", "name", "solid", "faces", "edges", *FIELDS}
                or body["solid"] is not True or type(body["name"]) is not str
                or type(body["tag"]) is not str or not body["tag"].isascii()
                or not body["tag"].isdigit() or not 0 < int(body["tag"]) < 2**64
                or body["tag"] in seen or type(body["faces"]) is not int or body["faces"] < 1
                or type(body["edges"]) is not int or body["edges"] < 0
                or any(type(body[k]) not in (float, int) or not math.isfinite(body[k])
                       or body[k] < 0 for k in FIELDS)
                or not body["area_mm2"] or not body["volume_mm3"]):
            raise ValueError("invalid solid properties")
        seen.add(body["tag"])


def select(report, args):
    validate(report)
    if type(args) is not dict or set(args) - {"tags"}:
        raise ValueError("invalid arguments")
    tags = args.get("tags")
    index = {b["tag"]: b for b in report["bodies"]}
    if tags is not None and (type(tags) is not list or len(tags) > 32
                             or any(type(t) is not str or t not in index for t in tags)
                             or len(tags) != len(set(tags))):
        raise ValueError("unknown or repeated snapshot tag")
    rows = [index[t].copy() for t in (tags or index)]
    result = {"count": len(rows), "bodies": rows}
    if len(rows) > 1:
        total = {k: round(math.fsum(b[k] for b in rows), n) for k, n in FIELDS.items()}
        result["total"] = dict(total, bodies_counted=len(rows), sheets_excluded=0,
                               note="sum of per-body values (overlap counted separately)")
    return result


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
            if (type(actual) not in (int, float) or not math.isfinite(actual)
                    or abs(expected["total"][key] - actual) > 10 ** -precision):
                raise ValueError("different totals")


def capture(root, part, *, baseline=False, fixture=None):
    _local(root)
    exe = root / "NXBIN/run_journal.exe"
    _local(exe)
    if not exe.is_file() or part.suffix.lower() != ".prt":
        raise ValueError("select an NX installation and PRT")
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
        subprocess.run([str(exe), str(folder / "read_solids.py")], cwd=folder, env=env,
                       check=True, timeout=120, stdin=subprocess.DEVNULL,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                       creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        path = folder / "result.json"
        if (_regular(path).st_size > 262144 or _snapshot(target)[-1] != identity[-1]
                or _snapshot(part) != identity):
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
