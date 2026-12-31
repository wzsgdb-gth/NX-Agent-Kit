"""Opt-in resident read-only lifecycle checks. Never start NX or change grants implicitly."""
import argparse
import json
from pathlib import Path
import re
import sys
import time

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from resident import session


def _require(condition):
    if not condition:
        raise ValueError("resident verification failed")


def _select(root, pid):
    report = session.discover(root)
    _require(report["partial"] is False)
    matches = [r for r in report["candidates"] if r["pid_hint"] == pid]
    _require(len(matches) == 1 and matches[0]["protocol"] == 2)
    return matches[0]["profile"]


def _valid_build(value):
    return type(value) is str and re.fullmatch("[0-9a-f]{32}", value) is not None


def _result(client, method):
    reply = client.ask(method)
    _require(type(reply) is dict and "error" not in reply and "preview_key" not in reply
             and type(reply.get("result")) is dict)
    return reply["result"]


def _read(client, pid, *, build_id=None):
    status = _result(client, "nx_status")
    # P9 writers also publish protocol 2 endpoints. Never release a writer.
    fields = {"connected", "work_part", "work_part_tag", "units", "session_pid"}
    actual = status.get("bridge_build")
    if "bridge_build" in status:
        _require(_valid_build(actual))
        fields.add("bridge_build")
    _require(set(status) == fields and (build_id is None or actual == build_id))
    _require(status["connected"] is True and type(status["work_part"]) is bool
             and type(status["session_pid"]) is int and status["session_pid"] == pid)
    tag = status["work_part_tag"]
    if not status["work_part"]:
        _require(tag is None and status["units"] is None)
        return None, None, None, None, actual
    _require(isinstance(tag, str) and re.fullmatch("[1-9][0-9]*", tag))
    _require(status["units"] in ("mm", "in", None))
    part = _result(client, "nx_part_info")
    _require(part["connected"] is True and part["work_part"] is True and part["work_part_tag"] == tag)
    counts = part["body_count"], part["feature_count"]
    _require(all(type(n) is int and 0 <= n <= 10000 for n in counts))
    return tag, status["units"], *counts, actual


def _removed(root, client):
    # A released client refuses even local reads. Check the original profile
    # through a new handle pinned to exactly the original descriptor.
    probe = session.Session(root, client.profile)
    probe.pinned = client.pinned
    try:
        probe.ask("nx_status")
    except FileNotFoundError:
        return
    raise ValueError("grant still present")


def _age(path):
    info = path.stat()
    created = getattr(info, "st_birthtime", info.st_ctime)
    return time.time() - created


def check(root: Path, pid: int, action: str = "check", *,
          build_id: str | None = None, expected_profile: str | None = None) -> dict:
    """Require one consistent read-only bridge, optionally pinned to a profile and build."""
    try:
        _require(build_id is None or _valid_build(build_id))
        _require(action in ("check", "release", "expiry") and type(pid) is int and pid > 0)
        _require(root.is_absolute() and not root.drive.startswith("\\")
                 and root.resolve(strict=True) == root and root.is_dir())
        profile = _select(root, pid)
        _require(expected_profile is None or (type(expected_profile) is str and profile == expected_profile))
        client = session.Session(root, profile)
        path = session.channel.state_path(profile)
        client.pinned = session.endpoint(profile, client.expected)
        _require(client.pinned.get("protocol") == 2 and client.pinned.get("pid") == pid)
        first = _read(client, pid, build_id=build_id)
        _require(_read(client, pid, build_id=build_id) == first and _select(root, pid) == profile)
        result = {"ok": True, "action": action, "pid_matched": True, "consistent_reads": 2,
                  "work_part": first[0] is not None, "units": first[1],
                   "body_count": first[2], "feature_count": first[3]}
        if action == "check":
            return result
        if action == "release":
            _require(session.endpoint(profile, client.expected) == client.pinned)
            reply = _result(client, "nx_release")
            _require(reply["release_requested"] is True and reply["model_modified"] is False)
            deadline = time.monotonic() + 5
            while path.exists() and time.monotonic() < deadline:
                time.sleep(0.05)
        else:
            # Match the historical G observation interval. Anchor elapsed time
            # to publication, not to the start of the external Python process.
            age = _age(path)
            _require(0 <= age < 875)
            start = time.monotonic() - age
            time.sleep(max(0, start + 875 - time.monotonic()))
            _require(_select(root, pid) == profile and _read(client, pid, build_id=build_id) == first)
            before = time.monotonic() - start
            _require(874 <= before < 900)
            time.sleep(max(0, start + 904 - time.monotonic()))
            after = time.monotonic() - start
            _require(903 <= after <= 910)
            result.update(available_at_s=round(before, 2), checked_after_s=round(after, 2))
        _require(not path.exists())
        _removed(root, client)
        return dict(result, endpoint_removed=True, new_request_rejected=True)
    except Exception:
        raise ValueError("resident_lifecycle_unverified") from None


class _Parser(argparse.ArgumentParser):
    def error(self, message):
        raise ValueError("invalid arguments")


def main(argv=None):
    parser = _Parser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--pid", type=int, required=True)
    parser.add_argument("--build-id")
    parser.add_argument("--action", choices=("check", "release", "expiry"), required=True)
    try:
        args = parser.parse_args(argv)
        result = check(args.root, args.pid, args.action, build_id=args.build_id)
    except (ValueError, KeyboardInterrupt):
        print(json.dumps({"ok": False, "error": "resident_lifecycle_unverified"}))
        return 2
    print(json.dumps(result, allow_nan=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
