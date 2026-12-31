"""stdio tools for the single reviewed foreground kart demo. No client edits."""

import importlib.util
import json
from pathlib import Path
import sys
import time


def load():
    path = Path(__file__).resolve().with_name("kart_live.py")
    spec = importlib.util.spec_from_file_location("nxak2_kart_live", str(path))
    live = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(live)
    return live


def request(action):
    live = load()
    channel = live.sibling("channel")
    path = channel.state_path(live.PROFILE)
    expected = live.identity()
    if action == "nxak_kart_status":
        if path.exists():
            channel.pin(path, expected)
            return {"state": "listener_record_present", "connected": False}
        status = live.STATUS
        if not status.exists():
            return {"state": "offline"}
        if status.resolve() != status or not status.is_file() or status.stat().st_size > 4096:
            raise ValueError("invalid status")
        data = json.loads(status.read_bytes())
        if data.get("binding") != expected:
            return {"state": "other_plan"}
        data.pop("binding")
        data["age_seconds"] = round(time.time() - data["updated"], 1)
        return data
    if action != live.REQUEST:
        raise ValueError("unknown action")
    if not path.exists():
        return {"state": "offline", "submitted": False}
    pin = channel.pin(path, expected)
    try:
        reply = channel.query(path, action, expected, pinned=pin)
        return reply["result"]
    except (OSError, EOFError, ValueError, KeyError, TypeError):
        return {"state": "uncertain", "retry": False}


def serve():
    from mcp.server.fastmcp import FastMCP
    mcp = FastMCP("nxak-kart")

    @mcp.tool()
    def nxak_kart_once() -> dict[str, object]:
        """Ask the waiting NX Kart Journal to show its single-use approval dialog.
        No automatic retries. Confirm in NX, then compare the returned task_id with status.
        """
        return request("nxak_kart_once")

    @mcp.tool()
    def nxak_kart_status() -> dict[str, object]:
        """Read last local progress. Match task_id. A listener record alone does not prove availability."""
        return request("nxak_kart_status")

    mcp.run(transport="stdio")


if __name__ == "__main__":
    if len(sys.argv) == 1:
        serve()
    elif sys.argv[1:] in (["--once"], ["--status"]):
        print(json.dumps(request("nxak_kart_" + sys.argv[1][2:]), allow_nan=False))
    else:
        raise SystemExit("Use no arguments for MCP, --once for a single request or --status.")
