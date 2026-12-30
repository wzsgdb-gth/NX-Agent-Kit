"""Check an explicitly selected bridge twice, using nx_status only."""
from pathlib import Path
import re
import sys

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent / "tools/preview2")]
from resident import session
import front_checks


def _hex(value, size):
    return type(value) is str and len(value) == size and re.fullmatch("[a-f0-9]+", value)


def _readonly(status, build_id):
    fields = {"connected", "work_part", "work_part_tag", "units", "session_pid", "bridge_build"}
    if (set(status) != fields or status["connected"] is not True
            or status["bridge_build"] != build_id or type(status["work_part"]) is not bool):
        raise ValueError()
    tag = status["work_part_tag"]
    if status["work_part"]:
        if (type(tag) is not str or not re.fullmatch("[1-9][0-9]{0,19}", tag)
                or int(tag) >= 2**64 or status["units"] not in ("mm", "in", None)):
            raise ValueError()
    elif tag is not None or status["units"] is not None:
        raise ValueError()


def _heartbeat(client, pid, channel, build_id):
    reply = client.ask("nx_status")
    status = reply["result"]
    if ("error" in reply or type(status) is not dict
            or type(status["session_pid"]) is not int or status["session_pid"] != pid):
        raise ValueError()
    if channel == "readonly":
        if "preview_key" in reply:
            raise ValueError()
        _readonly(status, build_id)
    else:
        front_checks.validate_before(status, shaft=True)
        if "preview_key" in reply and not _hex(reply["preview_key"], 64):
            raise ValueError()
        if build_id is not None and reply.get("preview_key") != build_id:
            raise ValueError()
    return status.copy(), reply.get("preview_key")


def check(root: Path, pid: int, profile: str, channel: str, build_id: str | None) -> dict:
    """Check protocol, process, channel and grant stability. Never expose endpoint data."""
    try:
        if (type(pid) is not int or not 1 <= pid < 2**31
                or type(profile) is not str or not re.fullmatch("res[a-f0-9]{24}", profile)
                or channel not in ("readonly", "preview")
                or (channel == "readonly" and not _hex(build_id, 32))
                or (channel == "preview" and build_id is not None and not _hex(build_id, 64))
                or not isinstance(root, Path) or not root.is_absolute()
                or str(root).startswith(("//", "\\")) or root.resolve(strict=True) != root):
            raise ValueError()
        client = session.Session(root, profile)
        before = session.endpoint(profile, client.expected).copy()
        if (type(before.get("protocol")) is not int or before["protocol"] != 2
                or type(before.get("pid")) is not int or before["pid"] != pid):
            raise ValueError()
        client.pinned = before.copy()
        first = _heartbeat(client, pid, channel, build_id)
        second = _heartbeat(client, pid, channel, build_id)
        after = session.endpoint(profile, client.expected)
        if (first != second or client.pinned != before or after != before
                or type(after.get("protocol")) is not int):
            raise ValueError()
    except (OSError, EOFError, ValueError, TypeError, RuntimeError, KeyError, AttributeError, OverflowError):
        raise ValueError("bridge_heartbeat_unverified") from None
    if channel == "readonly":
        return {"status": "readonly_verified", "build_verified": True}
    if build_id is None:
        return {"status": "preview_compatible", "build_verified": False}
    return {"status": "preview_verified", "build_verified": True}
