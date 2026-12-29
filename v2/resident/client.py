"""Explicit, installation-bound read-only client for the optional resident DLL."""

import argparse
import json
import re
from pathlib import Path

import channel
from engineering import installation_id

METHODS = ("nx_status", "nx_part_info", "nx_release")


def ask(root, profile, method):
    if not re.fullmatch("res[a-f0-9]{24}", profile) or method not in METHODS:
        raise ValueError("expected a resident profile and read-only method")
    root = Path(root)
    if not root.is_absolute() or not root.is_dir():
        raise ValueError("select an absolute local NX installation")
    path = channel.state_path(profile)
    if path.is_symlink() or path.parent.is_symlink() or path.stat().st_size > 1024:
        raise ValueError("unexpected profile")
    return channel.query(path, method, expected=installation_id(root))


def create(root, profile):
    from mcp.server.fastmcp import FastMCP

    server = FastMCP("nxak_resident_preview")

    @server.tool()
    def resident_status() -> dict[str, object]:
        """Request a live read-only heartbeat from the NX owner thread."""
        return ask(root, profile, "nx_status")

    @server.tool()
    def resident_part_info() -> dict[str, object]:
        """Count bodies and features. The read-only session remains open."""
        return ask(root, profile, "nx_part_info")

    @server.tool()
    def resident_release() -> dict[str, object]:
        """Revoke this read-only session. Restart manually from NX."""
        return ask(root, profile, "nx_release")

    return server


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", required=True, type=Path)
    parser.add_argument("--profile", required=True)
    parser.add_argument("operation", choices=(*METHODS, "stdio"))
    args = parser.parse_args()
    if args.operation == "stdio":
        create(args.root, args.profile).run(transport="stdio")
        return
    try:
        result = ask(args.root, args.profile, args.operation)
    except (OSError, EOFError, ValueError, KeyError, TypeError):
        parser.exit(
            2,
            "Resident session unavailable. Check the profile, installation and NX UI.\n",
        )
    print(json.dumps(result))
    if "error" in result:
        raise SystemExit(2)


if __name__ == "__main__":
    main()
