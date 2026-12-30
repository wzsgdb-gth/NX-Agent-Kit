"""Local operator CLI for the optional NXAK text-only skill store."""
import argparse
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import skill_store as store


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--store", type=Path, required=True)
    commands = parser.add_subparsers(dest="op", required=True)
    commands.add_parser("stage").add_argument("folder", type=Path)
    for op in ("inspect", "enable", "disable", "rollback", "remove"):
        sub = commands.add_parser(op)
        sub.add_argument("name")
        if op in ("inspect", "enable"):
            sub.add_argument("digest")
    commands.add_parser("history")
    commands.add_parser("list")
    args = parser.parse_args()
    try:
        if args.op == "stage":
            result = {"digest": store.stage(args.store, args.folder), "approved_by_stage": False}
        elif args.op == "inspect":
            result = store.inspect(args.store, args.name, args.digest)
        elif args.op == "history":
            result = {"events": store.history(args.store)}
        elif args.op == "list":
            result = {"items": store.catalog(args.store)}
        else:
            if args.op == "enable":
                store.enable(args.store, args.name, args.digest)
            else:
                action = {"disable": store.disable, "rollback": store.rollback, "remove": store.remove}
                action[args.op](args.store, args.name)
            result = {"action": args.op, "name": args.name}
        print(json.dumps({"ok": True, **result}, allow_nan=False))
        return 0
    except ValueError:
        print(json.dumps({"ok": False, "error": "check_store_snapshot_and_state"}))
        return 2


if __name__ == "__main__":
    sys.exit(main())
