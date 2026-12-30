"""Local read-only diagnostic targets. Never import or execute profile content."""
import argparse
from contextlib import contextmanager
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parent))
import diagnose as diag
import bridge_probe as probe
from doctor import unique_object
from recovery import read


def canonical(obj):
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("ascii")


def revision_id(value):
    if not isinstance(value, str) or not re.fullmatch("[a-f0-9]{64}", value):
        raise ValueError("invalid_revision")
    return value


def directory(store):
    store = Path(store).absolute()
    if store.resolve() != store or store == store.parent:
        raise ValueError("invalid_store")
    return store


@contextmanager
def exclusive(store):
    lock = store / ".profile-lock"
    try:
        lock.mkdir()
    except FileExistsError:
        raise ValueError("store_busy") from None
    try:
        yield
    finally:
        lock.rmdir()


def select(root):
    if root is not None and (not root.is_absolute() or root.drive.startswith(chr(92))
                             or root.resolve() != root.absolute()):
        raise ValueError("expected_local_installation")
    row, pid, conflict = probe.detect(root, separate=True)
    if not row:
        raise ValueError("select_installation")
    base = Path(row["root"])
    if not base.is_absolute() or base.resolve() != base or (root and base != root):
        raise ValueError("installation_mismatch")
    return row, pid, conflict


def describe(row):
    base = Path(row["root"])
    exe = Path(row["executable"])
    if exe not in (base / "NXBIN/ugraf.exe", base / "UGII/ugraf.exe"):
        raise ValueError("unexpected_executable")
    files = [exe]
    if any(os.path.lexists(base / folder / "run_journal.exe") for folder in ("NXBIN", "UGII")):
        files.append(diag.runner_path.select(base))
    for sub in ("NXBIN", "UGII"):
        for name in ("NXOpen.dll", "NXOpen.Utilities.dll"):
            path = base / sub / "managed" / name
            if path.is_file():
                files.append(path)
    if any(p.resolve() != p.absolute() or not p.is_file() for p in files):
        raise ValueError("invalid_installation_file")
    return {"schema": 1, "mode": "diagnostics_only", "protocol": 2,
            "root": str(base), "version": row["product_version"],
            "installation": {p.relative_to(base).as_posix(): probe.digest(p) for p in files},
            "bridge": {name: probe.digest(probe.BASE / "v2/resident" / name)
                       for name in ("Bridge.cs", "NxPlugin.cs")}}


def pointer(store):
    path = store / "active.json"
    try:
        path.lstat()
    except FileNotFoundError:
        return None, None
    data = json.loads(read(path, 1024), object_pairs_hook=unique_object)
    if not isinstance(data, dict) or set(data) != {"current", "previous"}:
        raise ValueError("invalid_selection")
    now = revision_id(data["current"])
    old = data["previous"]
    if old is not None and revision_id(old) == now:
        raise ValueError("invalid_selection")
    return now, old


def save_pointer(store, rev, old):
    with tempfile.NamedTemporaryFile(dir=store, delete=False) as out:
        tmp = Path(out.name)
        out.write(canonical({"current": rev, "previous": old}))
        out.flush()
        os.fsync(out.fileno())
    try:
        tmp.replace(store / "active.json")
    finally:
        tmp.unlink(missing_ok=True)


def inspect_target(row, pid, conflict, revision, raw):
    report = diag.diagnose(row, pid, conflict)
    if canonical(describe(row)) != raw:
        raise ValueError("installation_changed")
    fg = report["foreground"]
    ready = (fg.get("read_grant") == "confirmed" and fg.get("connected") is True
             and fg.get("work_part") is True and fg.get("units_api") == "verified"
             and fg.get("bodies_api") == "verified" and conflict is None)
    return {"revision": revision, "mode": "diagnostics_only", "write_allowed": False,
            "live_part_read_verified": ready,
            "diagnostic": report}


def prepare(store, root=None):
    store = directory(store)
    row, pid, conflict = select(root)
    raw = canonical(describe(row))
    revision = hashlib.sha256(raw).hexdigest()
    report = inspect_target(row, pid, conflict, revision, raw)
    store.mkdir(parents=True, exist_ok=True)
    with exclusive(store):
        path = store / (revision + ".json")
        try:
            with path.open("xb") as out:
                out.write(raw)
        except FileExistsError:
            if read(path, 16384) != raw:
                raise ValueError("damaged_candidate")
    return {**report, "selected": pointer(store)[0] == revision}


def verify(store, revision):
    path = store / (revision_id(revision) + ".json")
    try:
        raw = read(path, 16384)
    except OSError as exc:
        raise ValueError("candidate_unavailable") from exc
    if hashlib.sha256(raw).hexdigest() != revision:
        raise ValueError("damaged_candidate")
    data = json.loads(raw, object_pairs_hook=unique_object)
    if not isinstance(data, dict) or not isinstance(data.get("root"), str):
        raise ValueError("invalid_candidate")
    row, pid, conflict = select(Path(data["root"]))
    if canonical(describe(row)) != raw:
        raise ValueError("installation_changed")
    return inspect_target(row, pid, conflict, revision, raw)


def current(store):
    store = directory(store)
    rev, prev = pointer(store)
    if not rev:
        raise ValueError("no_active_profile")
    report = verify(store, rev)
    if pointer(store) != (rev, prev):
        raise ValueError("selection_changed")
    return {**report, "selected": True, "previous": prev}


def switch(store, revision, restore):
    store = directory(store)
    if not store.is_dir():
        raise ValueError("no_profiles")
    with exclusive(store):
        now, old = pointer(store)
        if restore:
            if old is None:
                raise ValueError("no_previous_profile")
            revision = old
        report = verify(store, revision)
        if now != revision:
            save_pointer(store, revision, now)
        return {**report, "selected": True, "previous": old if now == revision else now}


def activate(store, revision):
    return switch(store, revision, False)


def rollback(store):
    return switch(store, None, True)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--store", type=Path, default=Path.home() / ".nxak-v2/diagnostic-profiles")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("prepare").add_argument("--root", type=Path)
    commands.add_parser("activate").add_argument("revision")
    commands.add_parser("current")
    commands.add_parser("rollback")
    args = parser.parse_args()
    try:
        if args.command == "prepare":
            result = prepare(args.store, args.root)
        elif args.command == "activate":
            result = activate(args.store, args.revision)
        elif args.command == "current":
            result = current(args.store)
        else:
            result = rollback(args.store)
    except (ValueError, OSError, RuntimeError, TypeError, KeyError, subprocess.SubprocessError) as exc:
        message = str(exc)
        reason = message if re.fullmatch("[a-z_]{3,50}", message) else "check_local_profile"
        print(json.dumps({"error": reason, "write_allowed": False}))
        return 2
    print(json.dumps(result))
    return 0


if __name__ == "__main__":
    sys.exit(main())
