"""Version-scoped local observations. No grant, process ID or part data is persisted."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time

sys.path.insert(0, str(Path(__file__).resolve().parent))
import local_profile as lp
from remedies import instructions


def context(root):
    # Keep old diagnostic selections usable while independently invalidating history.
    extra = {"external_python": list(sys.version_info[:3])}
    for bin_dir in ("NXBIN", "UGII"):
        for name in ("NXOpen.UF.dll", "NXOpen.xml"):
            path = root / bin_dir / "managed" / name
            if path.is_file():
                if path.resolve() != path.absolute():
                    raise ValueError("unexpected_reference")
                extra[path.relative_to(root).as_posix()] = lp.probe.digest(path)
    for name in ("bridge_probe.py", "diagnose.py", "experience.py"):
        extra[name] = lp.probe.digest(Path(__file__).resolve().with_name(name))
    for name in ("channel.py", "resident/session.py"):
        extra[name] = lp.probe.digest(lp.probe.BASE / "v2" / name)
    return hashlib.sha256(lp.canonical(extra)).hexdigest()


def version_ok(value):
    return isinstance(value, list) and len(value) == 3 and all(
        type(n) is int and 0 <= n <= 65535 for n in value)


def load(path, revision, fingerprint):
    try:
        path.lstat()
    except FileNotFoundError:
        return {}, "empty"
    data = json.loads(lp.read(path, 4096), object_pairs_hook=lp.unique_object)
    if not isinstance(data, dict) or set(data) != {"schema","revision","context","history","checksum"}:
        raise ValueError("invalid_history")
    checksum = data.pop("checksum")
    if (checksum != hashlib.sha256(lp.canonical(data)).hexdigest()
            or data["revision"] != revision or data["schema"] != 1):
        raise ValueError("invalid_history")
    records = data["history"]
    if not isinstance(records, dict) or not set(records) <= {"foreground", "background"}:
        raise ValueError("invalid_history")
    for kind, entry in records.items():
        fields = {"checked_at"} if kind == "foreground" else {"checked_at", "embedded_python"}
        if (not isinstance(entry, dict) or set(entry) != fields
                or type(entry["checked_at"]) is not int or not 0 < entry["checked_at"] <= time.time()
                or kind == "background" and not version_ok(entry["embedded_python"])):
            raise ValueError("invalid_history")
    if data["context"] != fingerprint:
        return {}, "changed"
    return records, "matched"


def save(path, revision, fingerprint, history):
    data = dict(schema=1, revision=revision, context=fingerprint, history=history)
    data["checksum"] = hashlib.sha256(lp.canonical(data)).hexdigest()
    path.parent.mkdir(exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as out:
        tmp = Path(out.name)
        out.write(lp.canonical(data))
        out.flush()
        os.fsync(out.fileno())
    try:
        tmp.replace(path)
    finally:
        tmp.unlink(missing_ok=True)


def snapshot(store, record=False, background_root=None, target=None):
    store = lp.directory(store)
    before = lp.pointer(store)
    report = lp.current(store) if target is None else lp.verify(store, target)
    revision = report["revision"]
    diagnostic = report["diagnostic"]
    root = Path(diagnostic["root"])
    fingerprint = context(root)
    folder = store / "experience"
    if folder.resolve() != folder or folder.is_symlink():
        raise ValueError("invalid_history_directory")
    path = folder / (revision + ".json")
    history, state = load(path, revision, fingerprint)
    updates = {}
    if background_root is not None:
        requested = Path(background_root)
        if (not record or not requested.is_absolute() or requested != root
                or requested.resolve() != root or not diagnostic["background"].get("runner_present")):
            raise ValueError("check_explicit_root")
        evidence = lp.diag.background_probe(root)
        # The independent process may outlive a front-end read grant.
        report = lp.current(store)
        if report["revision"] != revision or context(root) != fingerprint:
            raise ValueError("installation_changed")
        diagnostic = report["diagnostic"]
        diagnostic["background"].update(evidence)
        if (evidence.get("execution") == "empty_session_verified"
                and evidence.get("license") == "session_only"
                and version_ok(evidence.get("embedded_python"))):
            updates["background"] = {"checked_at": int(time.time()),
                                     "embedded_python": evidence["embedded_python"]}
    fg, bg = diagnostic["foreground"], diagnostic["background"]
    live = (report["live_part_read_verified"] and fg.get("units") in ("mm","in")
            and type(fg.get("body_count")) is int and 0 <= fg["body_count"] <= 10000)
    if record and live:
        updates["foreground"] = {"checked_at": int(time.time())}
    if lp.pointer(store) != before:
        raise ValueError("selection_changed")
    if updates:
        history.update(updates)
        save(path, revision, fingerprint, history)
    return {"revision": revision, "selected": before[0] == revision,
            "history": history, "history_lookup": state, "recorded": sorted(updates),
            "live_part_read_verified": live, "background_execution": bg.get("execution"),
            "write_allowed": False, "diagnostic": diagnostic, "instructions": instructions(diagnostic)}


def observe(store, *, background_root=None):
    store = lp.directory(store)
    if not store.is_dir():
        raise ValueError("no_active_profile")
    with lp.exclusive(store):
        return snapshot(store, record=True, background_root=background_root)


def recall(store):
    return snapshot(store)


def find(store, root=None):
    """Resolve the exact previously prepared candidate without changing selection."""
    store = lp.directory(store)
    row, _, _ = lp.select(root)
    target = hashlib.sha256(lp.canonical(lp.describe(row))).hexdigest()
    if not (store / (target + ".json")).is_file():
        return {"next_action": "prepare_profile", "write_allowed": False, "history": {}}
    result = snapshot(store, target=target)
    result["next_action"] = "reuse_selection" if result["selected"] else "review_candidate"
    return result


def main():
    parser = argparse.ArgumentParser(allow_abbrev=False)
    parser.add_argument("--store", type=Path, default=Path.home() / ".nxak-v2/diagnostic-profiles")
    commands = parser.add_subparsers(dest="action", required=True)
    commands.add_parser("find").add_argument("--root", type=Path)
    commands.add_parser("recall")
    commands.add_parser("observe").add_argument("--background-root", type=Path)
    args = parser.parse_args()
    try:
        if args.action == "find":
            result = find(args.store, args.root)
        elif args.action == "observe":
            result = observe(args.store, background_root=args.background_root)
        else:
            result = recall(args.store)
        print(json.dumps(result))
        if args.action == "observe" and args.background_root and "background" not in result["recorded"]:
            return 1
        return 0
    except (ValueError, TypeError, OSError, KeyError, RuntimeError, subprocess.SubprocessError) as exc:
        safe = {"installation_changed","check_explicit_root","invalid_history","selection_changed",
                "store_busy","no_active_profile","select_installation","invalid_history_directory"}
        reason = str(exc) if str(exc) in safe else "check_profile_and_history"
        print(json.dumps({"error": reason, "write_allowed":False, "retry_allowed":False}))
        return 2


if __name__ == "__main__":
    sys.exit(main())
