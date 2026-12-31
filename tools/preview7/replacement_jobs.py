"""Read-only V1 task preflight and V2 acceptance evidence. Never submit or replay a job."""
import argparse
from collections import Counter
import json
from pathlib import Path
import re
import sys

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parent))
import workbuddy_full_model as model
from workbuddy_project import local, read, require

KEY = re.compile("[0-9a-f]{32}")


def record(path):
    obj = json.loads(read(path), object_pairs_hook=model.unique)
    require(type(obj) is dict)
    return obj


def scan(workspace):
    """A missing child of a verified workspace is different from an inaccessible workspace."""
    base = local(workspace)
    folder = base / "background_tasks"
    counts = Counter()
    try:
        folder.lstat()
    except FileNotFoundError:
        return {}
    for directory in local(folder).iterdir():
        try:
            require(KEY.fullmatch(directory.name))
            item = record(local(directory) / "state.json")
            require(item["task_id"] == directory.name)
            state = item["status"]
            require(state in ("succeeded", "failed", "queued", "running", "interrupted"))
            if state == "succeeded":
                require(item.get("geometry_verified") is True)
                result = record(directory / "result.json")
                require(result.get("reopened_verified") is True)
        except (OSError, ValueError, KeyError, TypeError, RecursionError):
            state = "unknown"
        counts[state] += 1
    return dict(counts)


def preflight(workspaces):
    require(set(workspaces) == {"user", "plugin"})
    counts = {}
    for label, path in workspaces.items():
        try:
            counts[label] = scan(path)
        except (OSError, ValueError):
            counts[label] = {"unreadable": 1}
    blocked = [k for k, states in counts.items() if set(states) - {"succeeded", "failed"}]
    return dict(v1_tasks=counts, retain_query_routes=blocked, cutover_allowed=False,
                retry_allowed=False, snapshot_only=True)


def check_fixture(connector, task, result, jobs, fixture, inspection=None):
    """Bind the selected V2 role to its receipt shape and storage. Only the two test fixtures."""
    require(KEY.fullmatch(task) and fixture in model.VOLUME)
    require(connector == model.request(fixture)["connector"])
    if connector == "nxak2-runtime":
        require(result["state"] == {"task_id": task, "status": "completed"}
                and result["reopened_verified"] is False)
        result = result["result"]
    require(result["task_id"] == task and result["state"] == "completed"
            and result["artifact_integrity"] == "matched" and result["shape"] == fixture)
    digest = result["artifact_sha256"]
    require(re.fullmatch("[0-9a-f]{64}", digest))
    folder = local(jobs) / task
    _, _, filename, volume = model.evidence(folder, fixture, digest)
    require(result["relative_path"] == "jobs/" + task + "/" + filename)
    require(result["dimensions_mm"] == (model.BOX if fixture == "box" else model.FLANGE))
    if fixture == "flange":
        require(result["volume_mm3"] == volume)
    if inspection is not None:
        model.measured(task, fixture, inspection)
    return dict(saved_digest_matched=True, reopen_report_matched=inspection is not None,
                retry_allowed=False, cutover_allowed=False)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(allow_abbrev=False, description=__doc__)
    for key in ("user", "plugin"):
        cli.add_argument("--" + key, type=Path, required=True)
    result = preflight(vars(cli.parse_args()))
    print(json.dumps(result, sort_keys=True))
    if result["retain_query_routes"]:
        raise SystemExit(2)
