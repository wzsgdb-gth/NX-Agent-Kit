# SPDX-License-Identifier: LicenseRef-NXAK-Personal-1.1
"""Review one failed compound job. Only --approve can launch a new job."""
import argparse
import json
import math
import os
from pathlib import Path
import subprocess
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parent))
import background as bg
import background_shapes as shapes
import csharp774
import recovery775
from p9.inspect_job import survey_job


def _review(root, key):
    path = bg.folder(key)
    status = bg.status(key)
    original = shapes.read_json(path / "status.json")
    started = path / "started"
    if (set(original) != {"state", "stage", "time", "diagnostic", "channel",
                          "request_digest", "runner_pin"}
            or type(original["time"]) not in (int, float) or not math.isfinite(original["time"])
            or not started.is_file() or started.is_symlink() or started.stat().st_nlink != 1
            or any(original[k] != v or status.get(k) != v for k, v in
                   dict(state="failed", stage="runner", diagnostic="runner_failed", channel="csharp").items())):
        raise ValueError("expected a pinned failed C# runner job")
    if any(p.suffix.lower() == ".prt" or p.name.lower() in
           ("saved.json", "csharp.json", "recovery_source.json", "status.tmp") for p in path.iterdir()):
        raise ValueError("output, transitional state or previous recovery present")
    step = shapes.read_json(path / "geometry_failure.json")
    if (set(step) != {"step"} or type(step["step"]) is not int
            or step["step"] != status.get("failed_operation")):
        raise ValueError("missing or inconsistent failed operation")
    request = shapes.read_json(path / "request.json")
    pin = bg.runner_binding(bg.runner(root))
    if pin != original["runner_pin"] or shapes.digest(request) != original["request_digest"]:
        raise ValueError("runner or source request changed")
    proposal = recovery775.suggest(request, dict(status, request_digest=original["request_digest"],
                                                 artifact_exists=False))
    out = dict(original=status, submitted=False, retry_allowed=False, survey_verified=False,
               drawing_verified=False, verification_scope="reopened_integrity_single_body_consistency_volume")
    if proposal:
        csharp774.validate(proposal["candidate_request"])
        binding = dict(source=key, record=original, failed_operation=step["step"],
                       candidate=proposal["candidate_digest"], scope=proposal["scope"])
        out.update(proposal=proposal, approval_digest=shapes.digest(binding))
    return out, pin


def _survey(root, new, proof, pin):
    candidate = proof["candidate_request"]
    if (new.get("artifact_integrity") != "matched" or new.get("reopened") is not True
            or new.get("channel") != "csharp" or new.get("shape") != "compound"
            or shapes.digest(dict(shape=new["shape"], params=new["dimensions_mm"])) != proof["candidate_digest"]
            or bg.runner_binding(bg.runner(root)) != pin):
        raise ValueError("unexpected recovery result")
    report = survey_job(root, new["task_id"])
    m = report["measurements"]
    if (report["task_id"] != new["task_id"] or report["artifact_sha256"] != new["artifact_sha256"]
            or report["artifact_integrity"] != "matched" or m["body_count"] != 1
            or m["consistency_faults"] != 0 or bg.runner_binding(bg.runner(root)) != pin
            or bg.status(new["task_id"], True) != new):
        raise ValueError("survey binding changed")
    shapes.verify_volume(m["volume_mm3"], candidate["params"]["expected_mm3"])
    return report


def recover(root, key, approve=None):
    out, pin = _review(root, key)
    marker = bg.folder(key).parent / ("recover-" + key + ".json")
    if os.path.lexists(marker):
        raise FileExistsError("recovery already claimed")
    if approve is None:
        return out
    if not approve or approve != out.get("approval_digest"):
        raise ValueError("recovery approval mismatch")
    proof = out["proposal"]

    def claim(task, digest):
        # Re-read all evidence after registration, immediately before launch.
        if digest != proof["candidate_digest"] or _review(root, key) != (out, pin):
            raise ValueError("recovery binding changed")
        folder = bg.folder(task)
        if task == key or shapes.digest(shapes.read_json(folder / "request.json")) != digest:
            raise ValueError("candidate request mismatch")
        data = dict(source=key, task_id=task, approval_digest=approve, candidate_digest=digest)
        # Never release a claim after launch uncertainty or allow a chain.
        for f in (marker, folder / "recovery_source.json"):
            with f.open("x", encoding="ascii") as stream:
                json.dump(data, stream)

    from mcp.server.fastmcp import FastMCP
    submit = bg.register(FastMCP("NXAK-recovery"), root, expected_runner=pin, before_launch=claim)
    result = submit(**proof["candidate_request"], engine="csharp")
    task = result["task_id"]
    out.update(submitted=True, task_id=task, new_status=result)
    print(json.dumps(dict(task_id=task, retry_allowed=False)), file=sys.stderr, flush=True)
    try:
        for _ in range(665):
            current = bg.status(task, True)
            out["new_status"] = current
            if current["state"] not in ("queued", "running"):
                break
            time.sleep(1)
        if current["state"] == "completed":
            out["survey"] = _survey(root, current, proof, pin)
            out["survey_verified"] = True
    except (OSError, RuntimeError, ValueError, KeyError, TypeError, subprocess.SubprocessError):
        out["diagnostic"] = "result_or_survey_unverified"
    return out


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--task-id", required=True)
    parser.add_argument("--jobs-home", type=Path)
    parser.add_argument("--approve")
    args = parser.parse_args()
    if args.jobs_home:
        bg.select_home(args.jobs_home)
    result = recover(args.root, args.task_id, args.approve)
    print(json.dumps(result, ensure_ascii=True, allow_nan=False))
    return 0 if result["survey_verified"] or (args.approve is None and "proposal" in result) else 2


if __name__ == "__main__":
    sys.exit(main())
