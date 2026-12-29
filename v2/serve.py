"""Start one isolated NXAK v2 server over MCP stdio."""

import argparse
from pathlib import Path

from mcp.server.fastmcp import FastMCP

from catalog import Catalog
from channel import query, state_path


def create(role, root, db):
    server = FastMCP("nxak_v2_" + role)
    if role == "api":
        index = Catalog(root, db)

        @server.tool()
        def dev_environment() -> dict[str, object]:
            """Report the explicitly selected installation, not live connectivity."""
            return index.environment()

        @server.tool()
        def dev_api_index() -> dict[str, object]:
            """Rebuild the local index from NXOpen XML and HXX files."""
            return index.rebuild()

        @server.tool()
        def dev_api_search(query: str, limit: int = 8) -> dict[str, object]:
            """Find documentation candidates; not evidence for Python bindings."""
            return index.search(query, limit)
    elif role == "runtime":

        def read(name):
            try:
                reply = query(state_path("default"), name)
            except (ValueError, OSError, EOFError, KeyError, TypeError):
                raise RuntimeError(
                    "Live journal unavailable or rejected. Check selected session."
                ) from None
            if "error" in reply:
                raise RuntimeError("NX read failed: " + reply["error"])
            return reply["result"]

        @server.tool()
        def nx_status() -> dict[str, object]:
            """Read active session state without revealing file names."""
            return read("nx_status")

        @server.tool()
        def nx_part_info() -> dict[str, object]:
            """Count bodies and features of the work part without editing it."""
            return read("nx_part_info")
    else:
        raise ValueError("unknown server")
    return server


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("role", choices=["api", "runtime"])
    parser.add_argument("--root", type=Path)
    parser.add_argument(
        "--db", type=Path, default=Path.home() / ".nxak-v2" / "docs.sqlite"
    )
    args = parser.parse_args()
    if args.role == "api" and not args.root:
        parser.error("api requires an explicit --root")
    create(args.role, args.root, args.db).run(transport="stdio")
