"""Plan and apply bounded diagnostic-profile recovery. Never resubmit NX tasks."""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import local_profile as lp
import core_recovery as records

ERRORS = (ValueError, OSError, RuntimeError, TypeError, KeyError, subprocess.SubprocessError)


def _summary(action, **details):
    return dict(action=action, write_allowed=False, retry_allowed=False, **details)


def _inspect(store):
    now, old = lp.pointer(store)
    if not now:
        return _summary("manual", reason="prepare_profile")
    raw = lp.read(store / (now + ".json"), 16384)
    if hashlib.sha256(raw).hexdigest() != now:
        return _summary("manual", reason="damaged_candidate")
    saved = json.loads(raw, object_pairs_hook=lp.unique_object)
    if (not isinstance(saved, dict) or set(saved) != {"schema", "mode", "protocol", "root",
            "version", "installation", "bridge"} or saved["mode"] != "diagnostics_only"
            or saved["schema"] != 1 or saved["protocol"] != 2):
        return _summary("manual", reason="unsupported_profile")
    root = Path(saved["root"])
    try:
        row, pid, conflict = lp.select(root)
    except ValueError as exc:
        if str(exc) != "select_installation":
            raise
        candidate = None
    else:
        candidate = lp.canonical(lp.describe(row))
        if candidate == raw:
            health = lp.inspect_target(row, pid, conflict, now, raw)
            return _summary("healthy", **{k:v for k,v in health.items() if k != "write_allowed"})
    previous = None
    if old:
        try:
            previous = lp.verify(store, old)
        except ERRORS:
            pass
    if previous:
        action, target = "rollback", old
        destination = previous["diagnostic"]["root"]
    elif candidate:
        action, target = "rebuild", hashlib.sha256(candidate).hexdigest()
        destination = str(root)
    else:
        return _summary("manual", reason="select_installation")
    observed = hashlib.sha256(candidate).hexdigest() if candidate else None
    evidence = dict(current=now, previous=old, target=target, observed=observed,
                    source=str(root), destination=destination)
    token = hashlib.sha256(lp.canonical([str(store), action, evidence])).hexdigest()
    return _summary(action, token=token, **evidence)


def plan(store):
    try:
        store = lp.directory(store)
        before = lp.pointer(store)
        result = _inspect(store)
        if lp.pointer(store) != before:
            return _summary("manual", reason="selection_changed")
        return result
    except ERRORS:
        return _summary("manual", reason="check_store_or_installation")


def apply(store, token):
    lp.revision_id(token)
    store = lp.directory(store)
    if not store.is_dir():
        raise ValueError("no_profiles")
    with lp.exclusive(store):
        decision = plan(store)
        if decision.get("token") != token or decision["action"] not in ("rollback", "rebuild"):
            raise ValueError("review_new_plan")
        now, old, target = decision["current"], decision["previous"], decision["target"]
        if decision["action"] == "rebuild":
            row, _, _ = lp.select(Path(decision["source"]))
            raw = lp.canonical(lp.describe(row))
            if hashlib.sha256(raw).hexdigest() != target:
                raise ValueError("installation_changed")
            path = store / (target + ".json")
            try:
                with path.open("xb") as stream:
                    stream.write(raw)
            except FileExistsError:
                if lp.read(path, 16384) != raw:
                    raise ValueError("damaged_candidate")
        result = lp.verify(store, target)
        if lp.pointer(store) != (now, old):
            raise ValueError("selection_changed")
        lp.save_pointer(store, target, now)
        return {**result, "action": decision["action"], "previous": now,
                "retry_allowed": False, "selected": True}


def main():
    parser = argparse.ArgumentParser(allow_abbrev=False)
    parser.add_argument("--store", type=Path, default=Path.home() / ".nxak-v2/diagnostic-profiles")
    commands = parser.add_subparsers(dest="operation", required=True)
    commands.add_parser("plan")
    commands.add_parser("apply").add_argument("token")
    commands.add_parser("job").add_argument("task_id")
    p9 = commands.add_parser("p9")
    p9.add_argument("profile")
    p9.add_argument("sequence", type=int)
    p9.add_argument("--request-id", required=True)
    args = parser.parse_args()
    try:
        if args.operation == "job":
            data = records.job(args.task_id, summary=True)
        elif args.operation == "p9":
            data = records.p9(args.profile, args.sequence, args.request_id)
        elif args.operation == "plan":
            data = plan(args.store)
        else:
            data = apply(args.store, args.token)
        if "diagnostic" in data:
            from remedies import instructions
            data["instructions"] = instructions(data["diagnostic"])
        print(json.dumps({"write_allowed": False, **data}))
        return int(data.get("manual_review", False) or data["action"] == "manual")
    except ERRORS:
        print(json.dumps(_summary("manual", reason="check_arguments_or_refresh_plan")))
        return 2


if __name__ == "__main__":
    sys.exit(main())
