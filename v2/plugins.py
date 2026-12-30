"""Operator entry point for the optional Skill and MCP hosts."""
import argparse
import json
from pathlib import Path
import sys


HOST = Path(__file__).resolve().parents[1] / "tools" / "hot-plugins"


def local(path):
    if (not path.is_absolute() or path.drive.startswith("\\")
            or ":" in str(path)[len(path.drive):] or ".." in path.parts
            or path.resolve() != path or path.is_symlink()):
        raise ValueError("expected local path")
    if sys.platform == "win32":
        import ctypes
        if ctypes.windll.kernel32.GetDriveTypeW(path.anchor) not in (2, 3, 6):
            raise ValueError("local drive required")


def main():
    cli = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    cli.add_argument("--root", required=True, type=Path)
    ops = cli.add_subparsers(dest="op", required=True)
    ops.add_parser("init")
    ops.add_parser("status")
    for kind in ("skill", "mcp"):
        admin = ops.add_parser(kind, add_help=False)
        admin.add_argument("command", nargs=argparse.REMAINDER)
    for op in ("serve", "pins"):
        server = ops.add_parser(op, allow_abbrev=False)
        server.add_argument("--skill", action="append", default=[], metavar="NAME[@SHA256]")
        server.add_argument("--allow", action="append", default=[], metavar="PLUGIN/TOOL[@SHA256]")
    args = cli.parse_args()
    root = args.root
    skills, mcp = root / "skills", root / "mcp"
    try:
        for directory in (root, skills, mcp):
            local(directory)
            if args.op == "init":
                directory.mkdir(exist_ok=True)
            if not directory.is_dir():
                raise ValueError("initialize plugin store first")
        sys.path.insert(0, str(HOST))
        import skill_store
        import mcp_store
        if args.op in ("skill", "mcp"):
            import registry_admin
            module, folder = (skill_store, skills) if args.op == "skill" else (mcp_store, mcp)
            return registry_admin.main(module, args.command, directory=folder)
        if args.op == "pins":
            import grant_policy
            argv = grant_policy.pins(args.skill, args.allow, lambda: skill_store.catalog(skills),
                                     lambda: mcp_store.catalog(mcp))
            print(json.dumps(dict(ok=True, args=argv)))
            return 0
        if args.op == "serve":
            import suite_host
            suite_host.create(root, args.allow, args.skill).run(transport="stdio")
            return 0
        print(json.dumps({"ok": True, "untrusted": True,
                          "skills": skill_store.catalog(skills),
                          "mcp": mcp_store.catalog(mcp)}))
        return 0
    except ImportError:
        cli.error("check the plugin package and optional MCP environment")
    except (ValueError, RuntimeError, OSError):
        cli.error("check local root, initialized stores and grants")


if __name__ == "__main__":
    sys.exit(main())
