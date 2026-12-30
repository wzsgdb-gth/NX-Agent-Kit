"""Offline consistency checks for previously saved bridge_check observations.

These unsigned reports cannot establish present access, grant identity or freshness.
No discovery, process inspection, DLL loading or file access is performed here.
"""
import math
from pathlib import Path
import re

_ACTIONS = ("check", "release", "expiry")
_REPORT = {
    "protocol", "action", "version", "installation_id", "fingerprint", "write_authorized",
    "automatic_retry", "process", "dll", "build_id", "status", "observation", "next_action",
}
_COMMON = {
    "ok", "action", "pid_matched", "consistent_reads", "work_part", "units", "body_count",
    "feature_count",
}


def _require(valid):
    if not valid:
        raise ValueError("invalid_bridge_observation")


def _identifier(text, length):
    return type(text) is str and len(text) == length and re.fullmatch("[0-9a-f]+", text)


def _process(data):
    _require(type(data) is dict and set(data) == {"pid", "started"})
    pid, started = data["pid"], data["started"]
    _require(type(pid) is int and 0 < pid <= 2147483647)
    _require(type(started) is str and re.fullmatch("[1-9][0-9]{0,18}", started)
             and int(started) <= 3155378975999999999)
    return pid, started


def _observation(action, row):
    fields = _COMMON.copy()
    if action in ("release", "expiry"):
        fields.update(("endpoint_removed", "new_request_rejected"))
    if action == "expiry":
        fields.update(("available_at_s", "checked_after_s"))
    _require(type(row) is dict and set(row) == fields)
    _require(row["action"] == action and row["ok"] is True and row["pid_matched"] is True
             and type(row["consistent_reads"]) is int and row["consistent_reads"] == 2)
    counts = row["body_count"], row["feature_count"]
    if row["work_part"] is True:
        _require(row["units"] in ("mm", "in", None)
                 and all(type(n) is int and 0 <= n <= 10000 for n in counts))
    else:
        _require(row["work_part"] is False and row["units"] is None and counts == (None, None))
    if action != "check":
        _require(row["endpoint_removed"] is True and row["new_request_rejected"] is True)
    if action == "expiry":
        before, after = row["available_at_s"], row["checked_after_s"]
        _require(all(type(n) in (float, int) and 0 < n <= 910 and math.isfinite(n)
                     for n in (before, after)))
        _require(874 <= before < 900 and 903 <= after <= 910)


def summarize(reports, *, version, fingerprint, installation_id, build_id, dll):
    """Validate reports against a caller-verified candidate and one process lifetime."""
    _require(type(reports) is list and type(version) is str and version.strip() and version.isprintable())
    _require(_identifier(fingerprint, 64) and _identifier(installation_id, 16)
             and _identifier(build_id, 32))
    _require(isinstance(dll, Path) and dll.is_absolute() and not str(dll).startswith(("//", "\\\\"))
             and ".." not in dll.parts and ":" not in str(dll)[len(dll.drive):]
             and dll.name == "NxakReadOnly_" + build_id + ".dll")
    identity = None
    actions = set()
    for report in reports:
        _require(type(report) is dict and set(report) == _REPORT)
        action = report["action"]
        _require(action in _ACTIONS and report["status"] == "observed"
                 and report["protocol"] == "nxak.local-bridge/1"
                 and report["write_authorized"] is False and report["automatic_retry"] is False
                 and report["version"] == version and report["fingerprint"] == fingerprint
                 and report["installation_id"] == installation_id and report["build_id"] == build_id
                 and report["dll"] == str(dll))
        _require(report["next_action"] == ("none" if action == "check" else "grant_ended"))
        process = _process(report["process"])
        _require(identity is None or identity == process)
        identity = process
        _observation(action, report["observation"])
        actions.add(action)
    return {
        "historical_only": True,
        "observed_actions": [name for name in _ACTIONS if name in actions],
        "release_verified": "release" in actions,
        "expiry_verified": "expiry" in actions,
    }
