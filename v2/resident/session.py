"""Discover metadata offline and pin one explicitly selected resident session."""

import hashlib
import json
import re
import secrets
import socket
import threading
import time
from pathlib import Path

import channel
from doctor import unique_object
from engineering import installation_id
from recovery import read

METHODS = ("nx_status", "nx_part_info", "nx_release")


def installation(root):
    path = Path(root)
    if not path.is_absolute() or not path.is_dir():
        raise ValueError("select an absolute local NX installation")
    return installation_id(path)


def endpoint(profile, expected):
    if not re.fullmatch("res[a-f0-9]{24}", profile):
        raise ValueError("select an explicit resident profile")
    path = channel.state_path(profile)
    if path.parent.resolve() != path.parent.absolute():
        raise ValueError("unexpected state directory")
    data = json.loads(read(path, 1024), object_pairs_hook=unique_object)
    if not isinstance(data, dict) or data.get("installation_id") != expected:
        raise ValueError("installation mismatch")
    port = data.get("port")
    key = data.get("secret")
    if (
        type(port) is not int
        or not 1 <= port <= 65535
        or not isinstance(key, str)
        or not re.fullmatch("[a-f0-9]{64}", key)
    ):
        raise ValueError("invalid endpoint")
    if set(data) == {"port", "secret", "installation_id"}:
        return data
    if (
        set(data) != {"port", "secret", "installation_id", "protocol", "pid"}
        or data["protocol"] != 2
        or type(data["pid"]) is not int
        or data["pid"] <= 0
    ):
        raise ValueError("unsupported resident metadata")
    if profile != "res" + hashlib.sha256(bytes.fromhex(key)).hexdigest()[:24]:
        raise ValueError("profile no longer matches the selected grant")
    return data


def discover(root):
    expected = installation(root)
    directory = channel.state_path("default").parent
    if directory.resolve() != directory.absolute():
        raise ValueError("unexpected state directory")
    candidates = []
    partial = False
    for file in directory.glob("live-res*.json"):
        profile = file.stem[5:]
        try:
            data = endpoint(profile, expected)
        except (OSError, ValueError, TypeError, RecursionError):
            continue
        if len(candidates) == 32:
            partial = True
            break
        candidates.append(
            {
                "profile": profile,
                "pid_hint": data.get("pid"),
                "protocol": data.get("protocol", 1),
            }
        )
    return {
        "installation_id": expected,
        "candidates": sorted(candidates, key=lambda row: row["profile"]),
        "partial": partial,
        "heartbeat_checked": False,
    }


class ConnectFailed(OSError):
    """No request bytes were sent. Only a read can reconnect automatically."""


def exchange(data, method):
    """Use the validated snapshot, never reopen a descriptor during a call."""
    key = bytes.fromhex(data["secret"])
    try:
        sock = socket.create_connection((channel.HOST, data["port"]), timeout=3)
    except OSError as exc:
        raise ConnectFailed("connection unavailable") from exc
    with sock:
        try:
            challenge = channel.read_exact(sock, 32, time.monotonic() + 3)
        except (OSError, EOFError) as exc:
            raise ConnectFailed("handshake unavailable") from exc
        rid = secrets.token_hex(16)
        channel.transmit(sock, key, b"query" + challenge, {"id": rid, "method": method})
        reply = channel.receive(sock, key, b"reply" + challenge + rid.encode())
        if reply.get("id") != rid:
            raise ValueError("response mismatch")
        return reply


class Session:
    def __init__(self, root, profile):
        self.expected = installation(root)
        if not re.fullmatch("res[a-f0-9]{24}", profile):
            raise ValueError("select an explicit resident profile")
        self.profile = profile
        self.pinned = None
        self.closed = False
        self.busy = threading.Lock()

    def ask(self, method):
        if method not in METHODS:
            raise ValueError("read-only endpoint")
        if not self.busy.acquire(blocking=False):
            raise ValueError("one request already in progress")
        try:
            if self.closed:
                raise ValueError("session released")
            for attempt in range(2):
                data = endpoint(self.profile, self.expected)
                if self.pinned is None:
                    self.pinned = data
                if data != self.pinned:
                    raise ValueError("endpoint changed; manually select a new profile")
                if method == "nx_release":
                    self.closed = True
                try:
                    reply = exchange(data, method)
                except ConnectFailed:
                    if self.closed or attempt:
                        raise
                    time.sleep(0.1)
                    continue
                if data.get("protocol") == 2 and reply.get("profile") != self.profile:
                    raise ValueError("wrong profile in response")
                if (
                    data.get("protocol") == 2
                    and method == "nx_status"
                    and "result" in reply
                ):
                    result = reply["result"]
                    if (
                        not isinstance(result, dict)
                        or result.get("session_pid") != data["pid"]
                    ):
                        raise ValueError("wrong process in heartbeat")
                return reply
        finally:
            self.busy.release()
