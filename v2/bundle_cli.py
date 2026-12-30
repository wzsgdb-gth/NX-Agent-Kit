"""Shared CLI for independently packaged NXAK editions."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import zipfile

import core_versions as versions
import package_v2 as pack


def main(edition, store_name, description):
    cli = argparse.ArgumentParser(description=description, allow_abbrev=False)
    commands = cli.add_subparsers(dest="action", required=True)
    for action in ("build", "verify", "check", "install", "activate", "status", "rollback", "path"):
        sub = commands.add_parser(action, allow_abbrev=False)
        if action in ("build", "verify", "check", "install"):
            sub.add_argument("zip", type=Path)
        if action in ("check", "activate"):
            sub.add_argument("--report", type=Path, required=True)
        if action == "activate":
            sub.add_argument("key")
        if action in ("install", "activate", "status", "rollback", "path"):
            sub.add_argument("--store", type=Path, required=True)
    if hasattr(edition, "detach"):
        detach = commands.add_parser("detach", allow_abbrev=False)
        detach.add_argument("key")
        detach.add_argument("--store", type=Path, required=True)
    if hasattr(edition, "serve"):
        serve = commands.add_parser("serve", allow_abbrev=False)
        serve.add_argument("--store", type=Path, required=True)
        serve.add_argument("--root", type=Path, required=True)
        serve.add_argument("--skill", action="append", default=[])
        serve.add_argument("--allow", action="append", default=[])
    args = cli.parse_args()
    try:
        if hasattr(args, "store"):
            if not args.store.is_absolute():
                raise ValueError("expected an absolute local store")
            args.store = args.store / store_name
        if args.action == "build":
            result = pack._build(args.zip.absolute(), pack.ROOT, edition.FILES)
        elif args.action == "verify":
            result = pack._verify(args.zip.absolute(), edition.FILES)
        elif args.action == "check":
            if os.path.lexists(args.report):
                raise FileExistsError()
            result = edition._run(edition.checked(args.zip.absolute()))
            with args.report.open("x", encoding="utf8") as stream:
                json.dump(result, stream, indent=2)
        elif args.action == "install":
            result = edition.install(args.store, args.zip.absolute())
        elif args.action == "activate":
            result = edition.activate(args.store, args.key, args.report.absolute())
        elif args.action == "detach":
            result = edition.detach(args.store, args.key)
        elif args.action == "serve":
            return edition.serve(args.store, args.root, args.skill, args.allow)
        elif args.action == "path":
            result = dict(directory=str(versions.active_root(args.store)))
        elif args.action == "status":
            result = versions.status(args.store)
        else:
            result = versions.rollback(args.store)
    except (ValueError, KeyError, OSError, TypeError, AttributeError, RuntimeError,
            zipfile.BadZipFile, subprocess.SubprocessError) as exc:
        label = "Core" if store_name == "nxak-core" else "Bundle"
        cli.exit(2, label + " operation refused: " + str(exc)[:850] + "\n")
    print(json.dumps(result, sort_keys=True))
