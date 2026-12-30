"""03.4 Sequential background jobs. A new directory is the unit of a single run."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import sys

if __package__:
    from . import batch_plan, batch_audit, build, plan
    from .measure_background import _local, _snapshot, _regular, _runner_stamp, pinned_runner
else:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import batch_plan
    import batch_audit
    import build
    import plan
    from measure_background import _local, _snapshot, _regular, _runner_stamp, pinned_runner


def summary(raw):
    requests = batch_plan.decode(raw)
    rows = [{"request_id": json.loads(item)["request_id"], "folder": f"{i:02d}",
             "params_mm": plan.evaluate(item)["plan"]["params"],
             "status": "not_started"} for i, item in enumerate(requests, 1)]
    return requests, {"protocol": "nxak.batch-result/1", "engine": "background",
                      "batch_sha256": hashlib.sha256(raw).hexdigest(), "items": rows,
                      "retry_allowed": False, "status": "prepared", "error": None}


def rejected(error):
    return {"protocol": "nxak.batch-result/1", "engine": "background", "items": [],
            "status": "rejected", "error": error, "retry_allowed": False}


def record(path, data):
    with path.open("xb") as stream:
        stream.write(json.dumps(data, allow_nan=False).encode())
        stream.flush()
        os.fsync(stream.fileno())


def run(raw, root, output, *, allow_write=False):
    try:
        requests, result = summary(raw)
    except ValueError:
        return rejected("invalid_batch")
    if allow_write is not True:
        return rejected("write_grant_required")
    try:
        root, output = Path(root), Path(output)
        _local(root)
        pinned = _runner_stamp(root)
        _local(output.parent)
        if not output.name or ":" in output.name or output.name.endswith((" ", ".")):
            raise ValueError("invalid output")
        output.mkdir(mode=0o700)
    except (OSError, ValueError, RuntimeError, TypeError):
        return rejected("check_installation_or_new_directory")

    result.update(status="uncertain", error="staging_failed")
    active = None
    done = []
    try:
        _local(output)
        manifest = output / "batch.json"
        build.exclusive(manifest, raw)
        record(output / "start.json", result)
        for item, row in zip(requests, result["items"], strict=True):
            result["error"] = "batch_or_runner_changed"
            if _snapshot(manifest)[-1] != result["batch_sha256"] or _runner_stamp(root) != pinned:
                break
            if os.path.lexists(output / "STOP"):
                result.update(status="stopped", error="stop_requested")
                break
            result["error"] = "item_unconfirmed"
            record(output / (row["folder"] + "-started.json"), {"request_id": row["request_id"]})
            active = row
            row["status"] = "uncertain"
            folder = output / row["folder"]
            with pinned_runner(root, pinned):
                reply = build.build(item, root, folder, allow_write=True)
            if reply.get("status") in ("uncertain", "rejected"):
                row.update(status=reply["status"], error=reply.get("error"))
                break
            batch_audit.verify_item(folder, item, reply)
            done.append((folder, item, reply, row))
            row.update(status="verified", model_sha256=reply["model_sha256"])
            active = None
            record(output / (row["folder"] + "-verified.json"), row)
        else:
            result["error"] = "final_audit_failed"
            for folder, item, reply, row in done:
                active = row
                batch_audit.verify_item(folder, item, reply)
                active = None
            if _snapshot(manifest)[-1] == result["batch_sha256"] and _runner_stamp(root) == pinned:
                result.update(status="verified", error=None)
    except Exception:
        # No transition to another job after an unconfirmed write or audit failure.
        if active is not None:
            active["status"] = "uncertain"
    try:
        record(output / "batch-receipt.json", result)
    except (OSError, TypeError, ValueError):
        result.update(status="uncertain", error="receipt_unconfirmed")
    return result


def audit(folder):
    """Read-only recheck of a completed batch. Never resumes an interrupted run."""
    folder = Path(folder)
    _local(folder)

    def read(path):
        if _regular(path).st_size > 16384:
            raise ValueError("oversized")
        return path.read_bytes()

    requests, expected = summary(read(folder / "batch.json"))
    report = plan.plan_receipt.parse(read(folder / "batch-receipt.json"))
    for raw, row in zip(requests, expected["items"], strict=True):
        child = folder / row["folder"]
        reply = plan.plan_receipt.parse(read(child / "receipt.json"))
        batch_audit.verify_item(child, raw, reply)
        row.update(status="verified", model_sha256=reply["model_sha256"])
    expected["status"] = "verified"
    if json.dumps(report, sort_keys=True) != json.dumps(expected, sort_keys=True):
        raise ValueError("batch mismatch")
    return expected


def main():
    cli = argparse.ArgumentParser(description="Preview, build or recheck a sequential batch")
    commands = cli.add_subparsers(dest="command", required=True)
    commands.add_parser("preview").add_argument("source")
    commands.add_parser("audit").add_argument("folder")
    execute = commands.add_parser("run")
    for field in ("root", "output", "approve"):
        execute.add_argument("--" + field, required=True)
    execute.add_argument("source")
    args = cli.parse_args()
    try:
        if args.command == "audit":
            result = audit(args.folder)
        else:
            raw = plan.read_source(args.source)
            _, result = summary(raw)
            if args.command == "run":
                if args.approve != result["batch_sha256"]:
                    result = rejected("approval_mismatch")
                else:
                    result = run(raw, args.root, args.output, allow_write=True)
    except (OSError, ValueError, RuntimeError, TypeError, OverflowError):
        if args.command == "audit":
            result = {**rejected("audit_unconfirmed"), "status": "uncertain"}
        else:
            result = rejected("check_batch_file")
    print(json.dumps(result, allow_nan=False))
    return {"prepared": 0, "verified": 0, "rejected": 2, "uncertain": 3, "stopped": 4}[result["status"]]


if __name__ == "__main__":
    sys.exit(main())
