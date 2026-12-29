"""Explicit, installation-bound read-only client for the optional resident DLL."""

import argparse
import json
import time
from pathlib import Path

from resident.session import METHODS, Session, discover


def ask(root, profile, method):
    return Session(root, profile).ask(method)


def create(root, profile):
    from mcp.server.fastmcp import FastMCP

    server = FastMCP("nxak_resident_preview")
    selected = Session(root, profile)

    def call(method):
        try:
            return selected.ask(method)
        except (OSError, EOFError, ValueError, KeyError, TypeError, RecursionError):
            raise ValueError(
                "Resident unavailable. Verify the profile and NX session."
            ) from None

    @server.tool()
    def resident_status() -> dict[str, object]:
        """Request a live read-only heartbeat from the NX owner thread."""
        return call("nx_status")

    @server.tool()
    def resident_part_info() -> dict[str, object]:
        """Count bodies and features. The read-only session remains open."""
        return call("nx_part_info")

    @server.tool()
    def resident_release() -> dict[str, object]:
        """Revoke this read-only session. Restart manually from NX."""
        return call("nx_release")

    return server


def main():
    parser = argparse.ArgumentParser(allow_abbrev=False)
    parser.add_argument("--root", required=True, type=Path)
    parser.add_argument("--profile")
    parser.add_argument("--samples", type=int, choices=range(1, 21))
    parser.add_argument("operation", choices=(*METHODS, "discover", "watch", "stdio"))
    args = parser.parse_args()
    if args.samples is not None and args.operation != "watch":
        parser.error("use --samples only with watch")
    if (args.operation == "discover") != (args.profile is None):
        parser.error("provide --profile for every operation except discover")
    try:
        if args.operation == "discover":
            print(json.dumps(discover(args.root)))
            return
        if args.operation == "stdio":
            create(args.root, args.profile).run(transport="stdio")
            return
        selected = Session(args.root, args.profile)
        if args.operation == "watch":
            for i in range(args.samples or 3):
                if i:
                    time.sleep(1)
                result = selected.ask("nx_status")
                if result.get("result", {}).get("connected") is not True:
                    parser.exit(2, "NX heartbeat unavailable.\n")
                print(
                    json.dumps(
                        {"sample": i + 1, "connected": True, "profile": args.profile}
                    ),
                    flush=True,
                )
            return
        result = selected.ask(args.operation)
    except (OSError, EOFError, ValueError, KeyError, TypeError, RecursionError):
        parser.exit(
            2,
            "Resident session unavailable. Check the profile, installation and NX UI.\n",
        )
    print(json.dumps(result))
    if "error" in result:
        raise SystemExit(2)


if __name__ == "__main__":
    main()
