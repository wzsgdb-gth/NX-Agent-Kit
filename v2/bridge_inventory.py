"""Read-only installation/candidate comparison. Never load or contact a bridge."""
import argparse
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import bridge_check as bridge
from resident import candidates, observations


def _match(row, folder, origin, stamped):
    # Static inventory may see both launchers. A stamped build binds exactly one.
    if not stamped or "executable" in row:
        return bridge.validate(row, folder, origin=origin)
    matches = []
    for sub in ("NXBIN", "UGII"):
        exe = Path(row["root"]) / sub / "ugraf.exe"
        if exe.is_file():
            try:
                matches.append(bridge.validate(dict(row, executable=str(exe)), folder, origin=origin))
            except ValueError:
                continue
    if len(matches) != 1:
        raise ValueError("ambiguous or missing build")
    return matches[0]


def inspect(roots, store, origin=None, reports=()):
    paths = candidates.discover(store)
    rows = bridge.local.compat_inventory.scan(roots)
    if not rows or len(reports) > 32:
        raise ValueError("expected installations and at most 32 reports")
    pending = {}
    for path in reports:
        if not path.is_absolute() or path.drive.startswith(chr(92)):
            raise ValueError("local history required")
        item = bridge.read(path)
        pending.setdefault(item["build_id"], []).append(item)
    entries = []
    excluded = 0
    seen = set()
    for row in rows:
        matches = []
        install = bridge.session.installation(Path(row["root"]))
        for folder in paths:
            data = bridge.read(folder / "candidate.json")
            if data.get("fingerprint") != row["fingerprint"]:
                continue
            try:
                dll, build = _match(row, folder, origin, "build_key" in data)
            except (ValueError, KeyError, OSError, TypeError):
                excluded += 1
                continue
            if build in seen:
                raise ValueError("duplicate build id")
            seen.add(build)
            past = observations.summarize(pending.pop(build, []), version=row["version"],
                                          fingerprint=row["fingerprint"], installation_id=install,
                                          build_id=build, dll=dll)
            matches.append(dict(folder=str(folder), build_id=build, history=past))
        action = ("prepare_in_new_directory" if not matches else
                  "review_candidate" if len(matches) == 1 else "choose_candidate")
        entries.append(dict(root=row["root"], version=row["version"], installation_id=install,
                            fingerprint=row["fingerprint"], candidates=matches, next_action=action))
    if pending:
        raise ValueError("unmatched history")
    if candidates.discover(store) != paths or bridge.local.compat_inventory.scan(roots) != rows:
        raise ValueError("inventory changed")
    return dict(protocol="nxak.bridge-inventory/1", installations=entries,
                unmatched_count=len(paths)-len(seen)-excluded, rejected_count=excluded,
                write_authorized=False, heartbeat_checked=False, automatic_load=False,
                next_action="choose_installation" if len(entries)>1 else entries[0]["next_action"])


def main():
    cli = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    cli.add_argument("--store", type=Path, required=True)
    cli.add_argument("--root", action="append", type=Path, default=[])
    cli.add_argument("--origin", type=Path)
    cli.add_argument("--report", action="append", type=Path, default=[])
    args = cli.parse_args()
    try:
        result = inspect(args.root, args.store, args.origin, args.report)
    except (OSError, ValueError, KeyError, TypeError, RuntimeError, OverflowError, AttributeError):
        print(json.dumps(dict(status="unverified", next_action="inspect_store_installation_and_reports",
                              write_authorized=False, automatic_load=False)))
        return 2
    print(json.dumps(result, allow_nan=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
