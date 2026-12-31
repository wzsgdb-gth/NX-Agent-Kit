"""Resolve a unique live, rollback-only preview target without submitting work."""
from pathlib import Path
import re

if __package__:
    from . import front, front_checks
else:
    import front
    import front_checks


def select_front(root: Path, profile: str | None = None, *, shaft=False, preview_key=None):
    """Return the pinned writer and its fresh status. Never fall back on explicit selection."""
    try:
        front.validate_preview_key(preview_key)
        found = front.session.discover(root)
        rows = found["candidates"]
        if found["partial"] is not False or type(rows) is not list or len(rows) > 32:
            raise ValueError
        if profile is not None:
            rows = [row for row in rows if row["profile"] == profile]
            if len(rows) != 1:
                raise ValueError
        selected = None
        seen = set()
        for row in rows:
            name = row["profile"]
            if not re.fullmatch("res[a-f0-9]{24}", name) or name in seen:
                raise ValueError
            seen.add(name)
            if type(row["protocol"]) is not int or row["protocol"] != 2:
                continue
            pid = row["pid_hint"]
            if type(pid) is not int or pid <= 0:
                raise ValueError
            try:
                writer = front.PreviewWriter(root, name)
                writer.expected_preview_key = preview_key
                status = writer.status()
                front_checks.validate_before(status, shaft=shaft)
            except (OSError, RuntimeError, ValueError, KeyError, TypeError):
                # Discovery also includes expired grants and read-only sessions.
                continue
            if status["session_pid"] != pid or selected is not None:
                raise ValueError
            selected = writer, status
        if selected is None:
            raise ValueError
        return selected
    except Exception as exc:
        raise ValueError("check_preview_session") from exc
