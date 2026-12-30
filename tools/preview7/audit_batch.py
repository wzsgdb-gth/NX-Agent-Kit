"""Read-only audit by default. Explicit approval runs one fixed plan once."""
import argparse
import json
from pathlib import Path
import sys

import threading

HERE = Path(__file__).resolve().parent
V2 = HERE / "v2" if (HERE / "v2").is_dir() else HERE.parents[1] / "v2"
sys.path[:0] = [str(HERE), str(V2)]
import background_batch as batch
import batch_receipt
import verify_job

PLANS = {
    "serial": ["box", "shaft", "flange"],
    "stop": ["flange", "shaft", "box"],
    "profile": ["plate", "extrude", "revolve", "arc_extrude"],
}


def item(root, job):
    shape = job["shape"]
    fixture = "serial_box" if shape == "box" else shape
    return verify_job.verify(root, job["task_id"], fixture, job["artifact_sha256"])


def watch(key, finished, events):
    # No submission in this thread. Do not query state before the atomic first save.
    progress = batch.location(key) / "progress.json"
    while not finished.wait(0.04):
        if not progress.is_file():
            continue
        state = batch.status(key)
        if state["state"] == "waiting" and len(state["jobs"]) == 1:
            first = state["jobs"][0]["task_id"]
            if batch.background.status(first)["state"] == "running":
                response = batch.status(key, stop=True)
                if response["stop_requested"] and response["state"] == "waiting":
                    events.append(first)
                return
        if len(state["jobs"]) > 1:
            return


def timeline(key, jobs, stopped):
    previous = 0
    for job in jobs:
        folder = batch.background.folder(job["task_id"])
        start = (folder / "started").stat().st_mtime_ns
        end = (folder / "status.json").stat().st_mtime_ns
        if not previous <= start <= end:
            raise ValueError("job timing inconsistent")
        if stopped and not start <= (batch.location(key) / "stop").stat().st_mtime_ns <= end:
            raise ValueError("stop not observed during first job")
        previous = end


def run(root, case, approval=None, audit=None):
    path = V2 / "examples" / (case + "-parts.json")
    plan = batch.preview(path, root)
    shapes = PLANS[case]
    if [i["request"]["shape"] for i in plan["items"]] != shapes:
        raise ValueError("unexpected fixtures")
    if approval is None and audit is None:
        return plan
    key = plan["fingerprint"]
    if (approval is not None and audit is not None) or key != (approval or audit):
        raise ValueError("review plan first")
    stopped = case == "stop"
    measured = []
    if approval is not None:
        if batch.location(key).exists():
            raise ValueError("already claimed")
        events = []
        done = threading.Event()
        if stopped:
            folders = Path.home() / ".nxak-v2/jobs"
            previous = set(folders.iterdir()) if folders.is_dir() else set()
            monitor = threading.Thread(target=watch, args=(key, done, events), daemon=True)
            monitor.start()
        def reopen(job):
            if stopped and (events != [job["task_id"]] or not (batch.location(key) / "stop").exists()):
                raise ValueError("stop monitor did not confirm first job")
            measured.append(item(root, job))
        try:
            batch.execute(path, root, key, verify_completed=reopen)
        finally:
            done.set()
            if stopped:
                monitor.join(3)
        if stopped and (len(events) != 1 or set(folders.iterdir()) - previous != {folders / events[0]}):
            raise ValueError("stop test inconclusive")
    jobs = batch_receipt.read_batch(key, shapes, stopped)
    timeline(key, jobs, stopped)
    if audit is not None:
        measured = [item(root, job) for job in jobs]
    if (len(jobs) != len(measured)
            or any(row["sha256"] != job["artifact_sha256"] for job, row in zip(jobs, measured))
            or jobs != batch_receipt.read_batch(key, shapes, stopped)):
        raise ValueError("batch changed")
    return dict(fingerprint=key, case=case, verified=True, stopped=stopped,
                mode="audit" if audit else "execution", jobs=jobs, measured=measured)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(allow_abbrev=False)
    cli.add_argument("case", choices=PLANS)
    cli.add_argument("--root", required=True, type=Path)
    action = cli.add_mutually_exclusive_group()
    action.add_argument("--approve")
    action.add_argument("--audit")
    args = cli.parse_args()
    try:
        print(json.dumps(run(args.root, args.case, args.approve, args.audit), allow_nan=False))
    except Exception as exc:
        print(json.dumps({"error": type(exc).__name__, "retry_allowed": False,
                          "action": "inspect_batch_progress"}))
        sys.exit(2)
