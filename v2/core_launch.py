"""Start one verified candidate service. Existing clients and V1 stay untouched."""
import argparse
import os
from pathlib import Path
import runpy
import sys
import zipfile

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parent))
import core_versions

SERVICES = ("adapt", "runtime", "api", "background")


def command(store, role, root, db=None):
    if role not in SERVICES or not root.is_absolute():
        raise ValueError("expected one supported role and an absolute NX root")
    if db is not None and (role != "api" or not db.is_absolute()):
        raise ValueError("database requires api and an absolute path")
    base = core_versions.active_root(store)
    script = base / "serve.py"
    if not script.is_file():
        raise ValueError("no candidate entry")
    args = [str(script), role, "--root", str(root)]
    if db is not None:
        if db.resolve().is_relative_to(Path(store).resolve()):
            raise ValueError("keep the database outside the release store")
        args.extend(["--db", str(db)])
    return args


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--store", required=True, type=Path)
    parser.add_argument("--root", required=True, type=Path)
    parser.add_argument("--db", type=Path)
    parser.add_argument("role", choices=SERVICES)
    args = parser.parse_args()
    if not sys.flags.isolated or sys.version_info[:2] != (3, 12) or sys.prefix == sys.base_prefix:
        parser.error("use external Python 3.12 in a virtual environment with -I -B")
    try:
        argv = command(args.store, args.role, args.root, args.db)
    except (ValueError, OSError, RuntimeError, zipfile.BadZipFile):
        parser.error("candidate unavailable or changed; review the selected version")
    # This process runs only the selected release; a switch affects future launches.
    sys.dont_write_bytecode = True
    os.environ["PYTHONDONTWRITEBYTECODE"] = "1"
    sys.path[0] = str(Path(argv[0]).parent)
    sys.argv = argv
    runpy.run_path(argv[0], run_name="__main__")


if __name__ == "__main__":
    main()
