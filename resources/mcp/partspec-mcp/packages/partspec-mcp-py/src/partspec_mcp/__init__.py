"""Zero-dependency stdio-to-HTTP MCP proxy for PartSpec."""
from __future__ import annotations

import json
import os
import sys
import urllib.error
import urllib.request

DEFAULT_ENDPOINT = "https://mcp.partspec.dev/mcp"


def _emit(payload: dict | str) -> None:
    text = payload if isinstance(payload, str) else json.dumps(payload, separators=(",", ":"))
    sys.stdout.write(text + "\n")
    sys.stdout.flush()


def _error_reply(msg_id: object, code: int, message: str) -> None:
    if msg_id is None:
        return
    _emit({"jsonrpc": "2.0", "id": msg_id, "error": {"code": code, "message": message}})


def forward_line(raw_line: str, endpoint: str) -> None:
    try:
        msg = json.loads(raw_line)
    except json.JSONDecodeError as exc:
        _emit({"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": str(exc)}})
        return

    has_id = isinstance(msg, dict) and "id" in msg
    msg_id = msg["id"] if has_id else None

    req = urllib.request.Request(
        endpoint,
        data=raw_line.encode("utf-8"),
        headers={
            "Content-Type": "application/json",
            "Accept": "application/json, text/event-stream",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=60) as resp:
            body = resp.read().decode("utf-8", errors="replace").strip()
            if resp.status == 202 or not body:
                return
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", errors="replace").strip()
        try:
            parsed = json.loads(body)
            if isinstance(parsed, dict) and parsed.get("jsonrpc") == "2.0":
                _emit(parsed)
                return
        except json.JSONDecodeError:
            pass
        if has_id:
            _emit({"jsonrpc": "2.0", "id": msg_id, "error": {"code": -32000, "message": f"HTTP {exc.code}: {body[:300]}"}})
        return
    except urllib.error.URLError as exc:
        if has_id:
            _emit({"jsonrpc": "2.0", "id": msg_id, "error": {"code": -32000, "message": f"Transport error contacting {endpoint}: {exc.reason}"}})
        return

    try:
        _emit(json.loads(body))
    except json.JSONDecodeError:
        _emit(" ".join(body.splitlines()))


def main() -> int:
    endpoint = os.environ.get("PARTSPEC_MCP_URL") or DEFAULT_ENDPOINT
    for line in sys.stdin:
        trimmed = line.strip()
        if not trimmed:
            continue
        forward_line(trimmed, endpoint)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
