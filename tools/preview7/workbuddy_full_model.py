"""07.62 acceptance of real WorkBuddy tools. Never submit a job from this CLI.

Use 'request' to print the arguments for one manual WorkBuddy invocation.
Pass the task and artifact digest returned by that client to 'verify'.
Only explicit --reopen starts licensed NX, on a copy of the verified part.
"""
import argparse
import hashlib
import json
import math
import os
from pathlib import Path
import re
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import workbuddy_project as wb

BOX = {"l": 24.0, "w": 16.0, "h": 8.0}
FLANGE = dict(od=80, id=30, h=10, pcd=60, hole_d=8, count=4)
VOLUME = dict(box=24 * 16 * 8, flange=math.pi * (40**2 - 15**2 - 4 * 4**2) * 10)
BOUNDS = dict(box=[0, 0, 0, 24, 16, 8], flange=[-40, -40, 0, 40, 40, 10])
RIMS = [[-30, 0, 10], [0, -30, 10], [0, 30, 10], [30, 0, 10]]


def require(ok):
    if not ok:
        raise ValueError("invalid or mismatched model evidence")


def request(fixture):
    require(fixture in VOLUME)
    return dict(connector="nxak2-runtime" if fixture == "box" else "nxak2-background",
                tool="nx_background_submit",
                arguments=(dict(length=BOX["l"], width=BOX["w"], height=BOX["h"])
                           if fixture == "box" else dict(shape="flange", params=FLANGE.copy())),
                poll="nx_background_status", result="nx_background_result",
                retry_allowed=False)


def unique(pairs):
    result = dict(pairs)
    require(len(result) == len(pairs))
    return result


def near(value, target, tolerance=.001):
    return type(value) in (int, float) and math.isclose(value, target, rel_tol=0, abs_tol=tolerance)


def point(values, target, tolerance=.001):
    return (type(values) is list and len(values) == len(target)
            and all(near(x, y, tolerance) for x, y in zip(values, target)))


def snapshot(path):
    before = wb.local(path, True).stat()
    require(0 < before.st_size <= 16 * 1024**2)
    with path.open("rb") as stream:
        digest = hashlib.file_digest(stream, "sha256").hexdigest()
    after = wb.local(path, True).stat()
    def identity(s):
        return s.st_dev, s.st_ino, s.st_size, s.st_mtime_ns
    require(identity(before) == identity(after))
    return identity(after), digest


def evidence(folder, fixture, digest):
    raw = tuple(wb.read(folder / f"{name}.json") for name in ("request", "saved", "status"))
    req, saved, status = (json.loads(data, object_pairs_hook=unique) for data in raw)
    expected = BOX if fixture == "box" else request(fixture)["arguments"]
    params = BOX if fixture == "box" else FLANGE
    require(req == expected and saved["request"] == expected)
    require(status["state"] == "completed" and status["shape"] == fixture
            and status["dimensions_mm"] == params and status["artifact_sha256"] == digest)
    if fixture == "flange":
        require(type(req["params"]["count"]) is int
                and type(saved["request"]["params"]["count"]) is int
                and type(status["dimensions_mm"]["count"]) is int
                and near(status["volume_mm3"], VOLUME[fixture])
                and status["volume_mm3"] == saved["volume_mm3"])
    filename = "block.prt" if fixture == "box" else "model.prt"
    stamp, actual = snapshot(folder / filename)
    require(digest == actual)
    return raw, stamp, filename, status.get("volume_mm3") if fixture == "flange" else None


def measured(task, fixture, report):
    require(report["scope"] == "reopened_copy" and report["task_id"] == task
            and report["units"] == "mm" and near(report["volume_mm3"], VOLUME[fixture])
            and point(report["bounds_mm"], BOUNDS[fixture], .01))
    if fixture == "box":
        require(report["faces"] == 6 and report["edges"] == 12 and report["cylinders"] == 0)
    else:
        require(report["side"] == "top" and len(report["rims"]) == len(RIMS)
                and report["faces"] == 8 and report["cylinders"] == 6
                and report["bore_counts"].get("through") == 5)
        for rim, center in zip(report["rims"], RIMS):
            require(near(rim["diameter_mm"], 8) and point(rim["center_mm"], center))
    return report


def native_home(*, select=False):
    """Use the same private job store as the native background connector."""
    import workbuddy_model as trusted
    from workbuddy_full_plugin import checked_sources
    package = trusted.LAB / "accept0762/engine"
    home = wb.local(package.parent / "background-home")
    require(str(home).isascii() and Path(sys.executable) == wb.executable(package))
    checked_sources(package, trusted.LAB / "accept0760/NXAK-07.60-V2.zip")
    if select:
        # Called only from the verifier CLI. No system or client settings change.
        os.environ.update(HOME=str(home), USERPROFILE=str(home), TEMP=str(home), TMP=str(home),
                          HOMEDRIVE=home.drive, HOMEPATH=str(home)[len(home.drive):])
    if Path.home() != home:
        raise ValueError("launch the verifier in the dedicated background profile")
    sys.path.insert(0, str(package / "v2"))
    import dc_mcp
    require(dc_mcp._build(wb.local(trusted.ROOT / "NXBIN/run_journal.exe", True)) == trusted.BUILD)


def reopen(task, fixture):
    import workbuddy_model as trusted
    if Path(sys.executable) == wb.executable(trusted.PACKAGE):
        trusted.validate_install()
    else:
        native_home()
    from p9.inspect_job import inspect_job
    if fixture == "flange":
        return inspect_job(trusted.ROOT, task, diameter_mm=8.0, expected_count=4, side="top")
    return inspect_job(trusted.ROOT, task)


def verify(task, digest, fixture, *, inspect=False):
    require(fixture in VOLUME and re.fullmatch("[a-f0-9]{32}", task)
            and re.fullmatch("[a-f0-9]{64}", digest))
    folder = wb.local(Path.home() / ".nxak-v2" / "jobs" / task)
    before = evidence(folder, fixture, digest)
    result = dict(fixture=fixture, task_id=task, artifact_sha256=digest, artifact_integrity="matched",
                  relative_path=f"jobs/{task}/{before[2]}", expected_mm3=VOLUME[fixture],
                  saved_volume_mm3=before[3], reopened_verified=False, client_origin_verified=False)
    if inspect:
        result["measurement"] = measured(task, fixture, reopen(task, fixture))
        result["reopened_verified"] = True
    require(before == evidence(folder, fixture, digest))
    return result


def main():
    parser = argparse.ArgumentParser(allow_abbrev=False, description=__doc__)
    actions = parser.add_subparsers(dest="action", required=True)
    for action in ("request", "verify"):
        cmd = actions.add_parser(action, allow_abbrev=False)
        cmd.add_argument("--fixture", required=True, choices=tuple(VOLUME))
        if action == "verify":
            cmd.add_argument("--task", required=True)
            cmd.add_argument("--sha256", required=True)
            cmd.add_argument("--native", action="store_true", help="Use the 0.7.63 background job directory")
            cmd.add_argument("--reopen", action="store_true", help="Start NX 1872 to inspect a copy")
    args = parser.parse_args()
    try:
        if args.action == "verify" and args.native:
            native_home(select=True)
        result = (request(args.fixture) if args.action == "request"
                  else verify(args.task, args.sha256, args.fixture, inspect=args.reopen))
        print(json.dumps(result, sort_keys=True, allow_nan=False))
    except (ValueError, TypeError, KeyError, OverflowError, RecursionError, OSError, RuntimeError) as exc:
        parser.exit(2, f"Verification failed ({type(exc).__name__}). Do not resubmit.\n")


if __name__ == "__main__":
    main()
