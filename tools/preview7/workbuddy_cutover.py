"""WorkBuddy staged cutover acceptance. Only a newly allocated clone can change.

Use the trusted installation's Python to run 'trial'. Its scratch directory
contains private profile data only for the duration of the trial. Switch and
rollback run as separate processes. Never use the clone as a client profile.
"""
import argparse
import asyncio
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory, NamedTemporaryFile

sys.path.insert(0, str(Path(__file__).resolve().parent))
import rehearse_workbuddy as wb
from workbuddy_project import local, executable

BACKUP = "original.bin"
NEXT = "candidate.bin"
ACTIVE = "profile-copy.bin"
MANIFEST = "transaction.json"


def digest(data):
    return hashlib.sha256(data).hexdigest()


def read(path):
    return wb.read(local(path, True))


def encode(obj):
    return (json.dumps(obj, ensure_ascii=False, allow_nan=False, indent=2) + "\n").encode()


def write_new(path, payload):
    with path.open("xb") as stream:
        stream.write(payload)
        stream.flush()
        os.fsync(stream.fileno())
    wb.require(read(path)[1] == payload)


def prepare(folder, original, package, root):
    local(folder.parent)
    wb.require(folder.name == "transaction")
    python = executable(local(package))
    local(python, True)
    local(root)
    wb.require(read(package / "v2/.venv/.nxak-managed-v2")[1] == b"NXAK2")
    parsed = wb.decode(original)
    servers = parsed["mcpServers"]
    wb.require(len({key.casefold() for key in servers}) == len(servers))
    candidate = wb.candidate(parsed, package, python, root, integrated=True)
    wb.require({key for key in servers if servers[key] != candidate["mcpServers"][key]} == set(wb.TARGETS))
    proposed = encode(candidate)
    wb.require(wb.decode(proposed) == candidate)
    folder.mkdir(mode=0o700)
    write_new(folder / BACKUP, original)
    write_new(folder / NEXT, proposed)
    write_new(folder / ACTIVE, original)
    manifest = encode(dict(schema=1, folder=str(folder), original=digest(original),
                           proposed=digest(proposed)))
    write_new(folder / MANIFEST, manifest)
    return digest(manifest)


def replace(folder, expected, payload):
    target = folder / ACTIVE
    with NamedTemporaryFile(dir=folder, delete=False) as stream:
        tmp = Path(stream.name)
        stream.write(payload)
        stream.flush()
        os.fsync(stream.fileno())
    try:
        wb.require(read(tmp)[1] == payload and read(target) == expected)
        os.replace(tmp, target)
    finally:
        tmp.unlink(missing_ok=True)
    wb.require(read(target)[1] == payload)


def transition(folder, pin, action):
    """Reject drift even when the only change is formatting. Never guess how to merge."""
    local(folder)
    wb.require(folder.name == "transaction" and action in ("switch", "rollback"))
    lock = folder / "exclusive.lock"
    with lock.open("xb"):
        pass
    try:
        raw = read(folder / MANIFEST)[1]
        wb.require(digest(raw) == pin)
        meta = json.loads(raw)
        wb.require(meta["schema"] == 1 and meta["folder"] == str(folder))
        original = read(folder / BACKUP)[1]
        wb.require(digest(original) == meta["original"])
        current = read(folder / ACTIVE)
        if action == "switch":
            desired = read(folder / NEXT)[1]
            wb.require(digest(desired) == meta["proposed"] and current[1] == original)
        else:
            desired = original
            wb.require(current[1] == original or digest(current[1]) == meta["proposed"])
        changed = current[1] != desired
        if changed:
            replace(folder, current, desired)
        return dict(action=action, changed=changed, verified=read(folder / ACTIVE)[1] == desired)
    finally:
        lock.unlink()


def invoke(action, folder, pin, reject=False):
    p = subprocess.run([sys.executable, "-I", "-B", str(Path(__file__).resolve()), action,
                        "--folder", str(folder), "--pin", pin],
                       capture_output=True, timeout=30)
    if reject:
        wb.require(p.returncode == 2 and p.stdout == b"")
    else:
        wb.require(p.returncode == 0)
        return json.loads(p.stdout)


def trial(source, workspace, package, root):
    local(workspace)
    wb.require(not workspace.is_relative_to(Path.home() / ".workbuddy"))
    wb.require(Path(sys.executable) == executable(package))
    before = read(source)
    try:
        with TemporaryDirectory(dir=workspace, prefix="clone-") as temp:
            scratch = Path(temp)
            folder = scratch / "transaction"
            pin = prepare(folder, before[1], package, root)
            wb.require(invoke("switch", folder, pin)["changed"])
            target = folder / ACTIVE
            active = read(target)
            parsed = wb.decode(active[1])
            launches = wb.checked_launches(parsed, package, root, False, integrated=True)
            checks = asyncio.run(wb.probe_stdio(launches, root, scratch))
            wb.require(checks["schemas_matched"] == 47 and checks["unbound_writes_rejected"])
            # Simulate an external editor without changing any real client settings.
            parsed["mcpServers"]["nxak_editor_fixture"] = {"disabled": True}
            edited = encode(parsed)
            replace(folder, active, edited)
            invoke("rollback", folder, pin, reject=True)
            wb.require(read(target)[1] == edited)
            replace(folder, read(target), active[1])
            wb.require(invoke("rollback", folder, pin)["changed"])
            wb.require(not invoke("rollback", folder, pin)["changed"])
            wb.require(read(target)[1] == before[1])
            wb.require(read(folder / BACKUP)[1] == before[1])
        wb.require(not scratch.exists())
    finally:
        wb.require(read(source) == before)
    return dict(scope="isolated_clone", targets=sorted(wb.TARGETS), original_preserved=True,
                schemas_matched=checks["schemas_matched"], unbound_writes_rejected=True,
                conflict_preserved=True, rollback_byte_exact=True, rollback_idempotent=True,
                backup_verified=True, scratch_removed=True, client_changed=False,
                nx_started=False, cutover_allowed=False)


def main():
    parser = argparse.ArgumentParser(allow_abbrev=False, description=__doc__)
    sub = parser.add_subparsers(dest="action", required=True)
    run = sub.add_parser("trial", allow_abbrev=False)
    run.add_argument("--source", type=Path, default=Path.home() / ".workbuddy/mcp.json")
    for key in ("package", "root", "workspace"):
        run.add_argument("--" + key, type=Path, required=True)
    for key in ("switch", "rollback"):
        change = sub.add_parser(key, allow_abbrev=False)
        change.add_argument("--folder", type=Path, required=True)
        change.add_argument("--pin", required=True)
    args = parser.parse_args()
    try:
        if args.action == "trial":
            result = trial(args.source, args.workspace, args.package, args.root)
        else:
            result = transition(args.folder, args.pin, args.action)
    except Exception:
        parser.exit(2, "Unexpected profile, changed transaction, or probe failure. No automatic retry.\n")
    print(json.dumps(result, sort_keys=True))


if __name__ == "__main__":
    main()
