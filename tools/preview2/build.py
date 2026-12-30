"""03.3 Single new background flange or stepped shaft. Never reopen the foreground session."""
import argparse
import hashlib
import json
import math
import os
from pathlib import Path
import subprocess
import sys

HERE = Path(__file__).resolve().parent
if __package__:
    from . import plan, prepare, hole_check, shaft_spec
    from .measure_background import _local, _regular, _snapshot, _runner_stamp, pinned_runner, reopen
else:
    sys.path.insert(0, str(HERE))
    import plan
    import prepare
    import hole_check
    import shaft_spec
    from measure_background import _local, _regular, _snapshot, _runner_stamp, pinned_runner, reopen


def exclusive(path, data):
    with path.open("xb") as stream:
        stream.write(data)


def launch(root, output, digest):
    library = HERE / "v2" if (HERE / "v2").is_dir() else HERE.parents[1] / "v2"
    for name in ("build_journal.py", "flange_spec.py", "flange_steps.py",
                 "plan.py", "plan_receipt.py", "shaft_spec.py", "solid_ops.py"):
        src = (library if name == "solid_ops.py" else HERE) / name
        _regular(src)
        exclusive(output / name, src.read_bytes())
    env = dict(os.environ, UGII_BASE_DIR=str(root), UGII_ROOT_DIR=str(root / "UGII") + os.sep,
               NXAK_BUILD_DIGEST=digest, PYTHONDONTWRITEBYTECODE="1")
    with (output / "runner.log").open("xb") as log:
        runner, _ = _runner_stamp(root)
        subprocess.run([str(runner), str(output / "build_journal.py")],
                       env=env, cwd=output, check=True, timeout=180, stdin=subprocess.DEVNULL,
                       stdout=log, stderr=subprocess.STDOUT,
                       creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    saved = output / "saved.json"
    if _regular(saved).st_size > 2048:
        raise ValueError("oversized response")
    result = plan.plan_receipt.parse(saved.read_bytes())
    if set(result) != {"digest", "volume_mm3"} or result["digest"] != digest:
        raise ValueError("wrong response")
    return result["volume_mm3"]


def close_number(value, expected, *, relative=0, absolute=0):
    return (type(value) in (float, int) and math.isfinite(value)
            and math.isclose(value, expected, rel_tol=relative, abs_tol=absolute))


def matches(actual, expected, params, volume):
    shaft = "segments" in params
    expected_faces = 2 * len(params["segments"]) + 1 if shaft else params["count"] + 4
    if (type(actual) is not dict or actual.get("units") != "mm"
            or type(actual.get("solid_count")) is not int or actual["solid_count"] != 1
            or type(actual.get("face_count")) is not int or actual["face_count"] != expected_faces):
        return False
    try:
        verifier = shaft_spec if shaft else hole_check
        verifier.verify(actual.get("cylinders"), params)
    except ValueError:
        return False
    bounds = actual.get("bounds")
    return (type(bounds) is list and len(bounds) == 6
            and all(close_number(x, y, absolute=0.001) for x, y in zip(bounds, expected["bounds_mm"]))
            and close_number(volume, expected["volume_mm3"], relative=0.001)
            and close_number(actual.get("volume_mm3"), expected["volume_mm3"], relative=0.001)
            and close_number(actual["volume_mm3"], volume, relative=0.000001))


def build(raw, root, output, *, allow_write=False):
    preview = prepare.prepare(raw, "background")
    reply = {"protocol": "nxak.build/1", "engine": "background",
             "request_id": preview["request_id"], "retry_allowed": False,
             "status": "rejected", "measured": None, "changes": [],
             "error": preview["error"], "recovery": "correct_request"}
    if preview["status"] != "prepared":
        return reply
    if allow_write is not True:
        return {**reply, "error": "write_grant_required"}
    try:
        root, output = Path(root), Path(output)
        _local(root)
        pinned = _runner_stamp(root)
        _local(output.parent)
        if not output.name or ":" in output.name or output.name.endswith((" ", ".")):
            raise ValueError("invalid output")
        output.mkdir(mode=0o700)
    except (OSError, TypeError, ValueError, RuntimeError):
        return {**reply, "error": "check_installation_or_new_directory"}
    digest = hashlib.sha256(raw).hexdigest()
    reply.update(status="uncertain", recovery="inspect_job_do_not_replay", changes=["job_directory"],
                 request_sha256=digest, error="staging_failed")
    try:
        _local(output)
        request = output / "request.json"
        exclusive(request, raw)
        reply["error"] = "build_unconfirmed"
        with pinned_runner(root, pinned):
            volume = launch(root, output, digest)
        part = output / "model.prt"
        snapshot = _snapshot(part)
        reply["changes"].append("model.prt")
        reply["error"] = "reopen_unconfirmed"
        normalized = preview["plan"]
        with pinned_runner(root, pinned):
            measured = reopen(root, part, shaft=True) if normalized["operation"] == "shaft" else reopen(root, part)
            _runner_stamp(root)
        if _snapshot(part) != snapshot or _snapshot(request)[-1] != digest:
            raise ValueError("changed while verifying")
        reply["error"] = "geometry_mismatch"
        if matches(measured, normalized["expected"], normalized["params"], volume):
            reply.update(measured=measured, model_sha256=snapshot[-1],
                         status="verified", error=None, recovery="none")
    except (OSError, ValueError, RuntimeError, OverflowError, TypeError, subprocess.SubprocessError):
        pass
    try:
        exclusive(output / "receipt.json", json.dumps(reply, allow_nan=False).encode())
    except (OSError, ValueError, TypeError):
        return {**reply, "status": "uncertain", "error": "receipt_unconfirmed",
                "recovery": "inspect_job_do_not_replay"}
    return reply


def main():
    cli = argparse.ArgumentParser(description="Build and reopen one new background flange or stepped shaft")
    cli.add_argument("source")
    cli.add_argument("--root", required=True)
    cli.add_argument("--output", required=True, help="new absolute job directory")
    cli.add_argument("--allow-write", action="store_true", help="authorize this one new job")
    args = cli.parse_args()
    try:
        raw = plan.read_source(args.source)
    except OSError:
        print("Cannot read input", file=sys.stderr)
        return 1
    result = build(raw, args.root, args.output, allow_write=args.allow_write)
    print(json.dumps(result, allow_nan=False))
    return {"verified": 0, "rejected": 2, "uncertain": 3}[result["status"]]


if __name__ == "__main__":
    sys.exit(main())
