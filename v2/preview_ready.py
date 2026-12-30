"""Prepare or review one local rollback-only preview DLL. Never load it."""
import argparse
import json
import os
from pathlib import Path
import re
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import local_check as local
import preview_build
from resident import build_key, session, target

PROTOCOL = "nxak.preview-ready/1"
DLL = "NxakPreview079.dll"


class Stop(ValueError):
    pass


def record(row, key, dll):
    stamp = build_key._stamp(dll)
    digest = build_key._digest(dll, stamp)
    if stamp != build_key._stamp(dll):
        raise Stop("review_changed_files")
    return dict(protocol=PROTOCOL, fingerprint=row["fingerprint"], version=row["version"],
                build_key=key, dll_sha256=digest, preview_only=True)


def validate(row, key, folder):
    dll = folder / DLL
    if (folder.resolve(strict=True) != folder
            or set(folder.iterdir()) != {dll, folder / "preview.json"}):
        raise Stop("inspect_cache_or_choose_new_store")
    saved = json.loads(local.repair.read(folder / "preview.json"), object_pairs_hook=local.repair.unique)
    expected = record(row, key, dll)
    if saved != expected or saved["preview_only"] is not True:
        raise Stop("inspect_cache_or_choose_new_store")
    return expected


def review_process(row, pid):
    try:
        process = target.select(row, pid)
        if process is None:
            return None, "start_matching_nx_then_review"
        found = session.discover(Path(row["root"]))
        occupied = found["partial"] or any(
            item["pid_hint"] in (None, process["pid"]) for item in found["candidates"])
        if target.select(row, pid) != process:
            raise Stop("rescan_process")
        return process, "check_existing_bridge" if occupied else "load_in_idle_test_session_and_confirm"
    except Stop:
        raise
    except (ValueError, KeyError, OSError, RuntimeError, TypeError) as exc:
        raise Stop("check_installation_and_pid") from exc


def run(action, root, store, key, pid=None, expected=None, *, executable=None):
    if (action not in ("prepare", "review") or (pid is not None and action != "review")
            or not re.fullmatch("[0-9a-f]{64}", key)):
        raise Stop("rescan_machine_plan")
    if ((action == "review" and not re.fullmatch("[0-9a-f]{64}", expected or ""))
            or (action == "prepare" and expected is not None)):
        raise Stop("check_prepared_sha256")
    original = local.choose(root)
    row = original if executable is None else dict(original, executable=executable)
    installation = Path(row["root"])
    if preview_build.identity(row) != key:
        raise Stop("rescan_machine_plan")
    if action == "review":
        row = dict(row, executable=str(preview_build._executable(installation, row)))
    if (not store.is_absolute() or store.drive.startswith(chr(92))
            or ":" in str(store)[len(store.drive):] or store.is_relative_to(installation)
            or not store.is_dir() or store.resolve(strict=True) != store):
        raise Stop("choose_local_store_outside_nx")
    folder = store / key
    dll = folder / DLL
    created = False
    if not os.path.lexists(folder):
        if action == "review":
            raise Stop("prepare_first")
        local.output_folder(folder, installation)
        if preview_build.build(row, folder) != dll:
            raise Stop("check_compiler_output")
        info = record(row, key, dll)
        local.assert_same(original)
        if preview_build.identity(row) != key:
            raise Stop("rescan_machine_plan")
        local.write(folder / "preview.json", info)
        created = True
    info = validate(row, key, folder)
    process, step = None, "review"
    if action == "review":
        if info["dll_sha256"] != expected:
            raise Stop("check_prepared_sha256")
        process, step = review_process(row, pid)
    local.assert_same(original)
    if preview_build.identity(row) != key or validate(row, key, folder) != info:
        raise Stop("rescan_machine_plan")
    if process and target.select(row, pid) != process:
        raise Stop("rescan_process")
    return dict(info, status="candidate_matches", created=created, root=row["root"],
                dll=str(dll), process=process, next_action=step, write_authorized=False,
                automatic_load=False, heartbeat_checked=False)


def main():
    cli = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    cli.add_argument("action", choices=("prepare", "review"))
    cli.add_argument("--root", type=Path)
    cli.add_argument("--pid", type=int)
    cli.add_argument("--executable", help="exact installed ugraf.exe from the foreground route")
    cli.add_argument("--store", type=Path, required=True)
    cli.add_argument("--build-key", required=True)
    cli.add_argument("--sha256")
    args = cli.parse_args()
    try:
        result = run(args.action, args.root, args.store, args.build_key, args.pid, args.sha256,
                     executable=args.executable)
    except (ValueError, OSError, KeyError, TypeError, RuntimeError, subprocess.SubprocessError) as exc:
        print(json.dumps(dict(status="unverified", write_authorized=False, automatic_load=False,
                              next_action=str(exc) if isinstance(exc, Stop) else "check_installation_and_cache")))
        return 2
    print(json.dumps(result, allow_nan=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
