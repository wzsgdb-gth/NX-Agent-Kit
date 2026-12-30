"""Build, validate and observe one installation-specific read-only bridge."""
import argparse
import json
from pathlib import Path
import re
import subprocess
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import local_check as local
import bridge_probe as compiler
from resident import lifecycle, session, target

LIVE = ("check", "release", "expiry")
PROTOCOL = "nxak.local-bridge/1"


class Halt(ValueError):
    pass


def require(ok, reason="rebuild_required"):
    if not ok:
        raise Halt(reason)


def inputs(row):
    root = Path(row["root"])
    candidates = [root / sub / "ugraf.exe" for sub in ("NXBIN", "UGII")]
    found = [exe for exe in candidates if exe.is_file()]
    require(found, "select_unambiguous_executable")
    return dict(root=row["root"], product_version=row["version"], executable=str(found[0]))


def read(path):
    return json.loads(local.repair.read(path), object_pairs_hook=local.repair.unique)


def validate(row, folder):
    require(folder.is_absolute() and not folder.drive.startswith(chr(92))
            and folder.resolve(strict=True) == folder and folder.is_dir())
    data = read(folder / "candidate.json")
    key = data["build_id"]
    require(isinstance(key, str) and re.fullmatch("[a-f0-9]{32}", key))
    sub = data["directory"]
    require(isinstance(sub, str) and re.fullmatch("ro-[0-9a-f]{8}-[a-z0-9_-]+", sub))
    dll = folder / sub / ("NxakReadOnly_" + key + ".dll")
    require(dll.resolve(strict=True) == dll and dll.is_file() and dll.stat().st_nlink == 1)
    expected = compiler.snapshot(compiler.inputs(inputs(row), stamped=True))
    record = read(dll.with_name("build.json"))
    require(record["measure"] is False and record["root"] == row["root"]
            and record["version"] == row["version"] and record["build_id"] == key
            and record["inputs"] == expected and record["dll_sha256"] == compiler.digest(dll))
    require(data == dict(protocol=PROTOCOL, directory=sub, build_id=key,
                         fingerprint=row["fingerprint"], dll_sha256=record["dll_sha256"]))
    return dll, key


def run(action, root, folder, pid=None):
    require(action in ("prepare", "review", *LIVE), "unknown_action")
    row = local.choose(root)
    root = Path(row["root"])
    selected = inputs(row)
    proc = target.select(selected, pid)
    result = dict(protocol=PROTOCOL, action=action, version=row["version"],
                  installation_id=session.installation(root), fingerprint=row["fingerprint"],
                  write_authorized=False, automatic_retry=False, process=proc)
    if action == "prepare":
        local.output_folder(folder, root)
        built = compiler.build(selected, folder, stamped=True)
        require("dll" in built, "review_compile_error")
        local.assert_same(row)
        local.write(folder / "candidate.json",
                    dict(protocol=PROTOCOL, directory=Path(built["dll"]).parent.name,
                         build_id=built["build_id"], fingerprint=row["fingerprint"],
                         dll_sha256=built["dll_sha256"]))
    try:
        dll, key = validate(row, folder)
    except (ValueError, KeyError, TypeError, OSError):
        raise Halt("rebuild_required") from None
    result.update(dll=str(dll), build_id=key)
    require(target.select(selected, pid) == proc, "rescan_process")
    if action not in LIVE:
        next_action = "start_matching_nx"
        if proc:
            grants = session.discover(root)
            require(not grants["partial"], "inspect_existing_grants")
            active = [item for item in grants["candidates"] if item["pid_hint"] == proc["pid"]]
            require(len(active) <= 1, "inspect_existing_grants")
            next_action = "check_existing_bridge" if active else "load_in_nx_and_confirm"
        return dict(result, status="candidate_matches", next_action=next_action)
    require(proc is not None, "start_matching_nx")
    try:
        observed = lifecycle.check(root, proc["pid"], action, build_id=key)
        local.assert_same(row)
        require(target.select(selected, pid) == proc and validate(row, folder) == (dll, key))
    except (ValueError, KeyError, TypeError, RuntimeError, OSError, subprocess.SubprocessError):
        raise Halt("inspect_session_do_not_replay") from None
    return dict(result, status="observed", observation=observed,
                next_action="none" if action == "check" else "grant_ended")


def main():
    cli = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    cli.add_argument("action", choices=("prepare", "review", *LIVE))
    cli.add_argument("--root", type=Path)
    cli.add_argument("--pid", type=int)
    cli.add_argument("--out", type=Path, required=True)
    args = cli.parse_args()
    try:
        report = run(args.action, args.root, args.out, args.pid)
    except (ValueError, OSError, RuntimeError, TypeError, KeyError, KeyboardInterrupt,
            subprocess.SubprocessError) as exc:
        reason = str(exc) if isinstance(exc, Halt) else "inspect_installation_and_process"
        print(json.dumps(dict(status="unverified", next_action=reason, automatic_retry=False,
                              write_authorized=False)))
        return 2
    print(json.dumps(report, allow_nan=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
