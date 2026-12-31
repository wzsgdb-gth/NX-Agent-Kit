"""Local operator CLI for the optional NXAK snapshot store."""
import argparse
import json
from pathlib import Path
import sys

def main(store, argv=None, *, directory=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    if directory is None:
        parser.add_argument("--store", type=Path, required=True)
    else:
        parser.set_defaults(store=directory)
    commands = parser.add_subparsers(dest="op", required=True)
    commands.add_parser("discover").add_argument("folder", type=Path)
    commands.add_parser("inventory").add_argument("--after")
    stage = commands.add_parser("stage")
    stage.add_argument("folder", type=Path)
    stage.add_argument("--if-digest")
    for op in ("inspect", "enable", "disable", "rollback", "remove"):
        sub = commands.add_parser(op)
        sub.add_argument("name")
        if op in ("inspect", "enable"):
            sub.add_argument("digest")
        if op != "inspect":
            sub.add_argument("--if-event", type=int)
    commands.add_parser("history")
    commands.add_parser("list")
    args = parser.parse_args(argv)
    try:
        if args.op == "discover":
            result = store.discover(args.folder)
        elif args.op == "inventory":
            result = store.inventory(args.store, args.after)
        elif args.op == "stage":
            digest = store.stage(args.store, args.folder, if_digest=args.if_digest)
            result = {"digest": digest, "approved_by_stage": False}
        elif args.op == "inspect":
            result = store.inspect(args.store, args.name, args.digest)
        elif args.op == "history":
            result = {"events": store.history(args.store)}
        elif args.op == "list":
            result = {"items": store.catalog(args.store)}
        else:
            if args.op == "enable":
                store.enable(args.store, args.name, args.digest, if_event=args.if_event)
            else:
                action = {"disable": store.disable, "rollback": store.rollback, "remove": store.remove}
                action[args.op](args.store, args.name, if_event=args.if_event)
            result = {"action": args.op, "name": args.name}
        print(json.dumps({"ok": True, **result}, allow_nan=False))
        return 0
    except ValueError:
        print(json.dumps({"ok": False, "error": "check_store_snapshot_and_state"}))
        return 2
