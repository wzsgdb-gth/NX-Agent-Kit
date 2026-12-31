"""Local one-request-per-connection transport. Compatible with Python 3.7."""

import hashlib
import hmac
import json
import os
import secrets
import socket
import struct
import time
from pathlib import Path

MAX_FRAME = 32768
HOST = "127.0.0.1"


def read_exact(sock, size, deadline):
    data = bytearray()
    while len(data) < size:
        left = deadline - time.monotonic()
        if left <= 0:
            raise TimeoutError("read timeout")
        sock.settimeout(left)
        block = sock.recv(size - len(data))
        if not block:
            raise EOFError("truncated frame")
        data.extend(block)
    return bytes(data)


def transmit(sock, key, context, value):
    raw = json.dumps(
        value, allow_nan=False, ensure_ascii=False, separators=(",", ":")
    ).encode("utf8")
    if not 1 <= len(raw) <= MAX_FRAME:
        raise ValueError("invalid frame length")
    mac = hmac.digest(key, context + raw, "sha256")
    sock.sendall(struct.pack("!I", len(raw)) + mac + raw)


def receive(sock, key, context):
    deadline = time.monotonic() + 3
    size = struct.unpack("!I", read_exact(sock, 4, deadline))[0]
    if not 1 <= size <= MAX_FRAME:
        raise ValueError("invalid frame length")
    stamp = read_exact(sock, 32, deadline)
    raw = read_exact(sock, size, deadline)
    if not hmac.compare_digest(stamp, hmac.digest(key, context + raw, "sha256")):
        raise ValueError("authentication failed")
    obj = json.loads(raw.decode("utf8"))
    if not isinstance(obj, dict):
        raise TypeError("expected object")
    return obj


def state_path(profile):
    if not profile.isascii() or not profile.isalnum() or len(profile) > 32:
        raise ValueError("invalid profile")
    return Path.home() / ".nxak-v2" / ("live-" + profile + ".json")


def _endpoint(path, expected):
    with Path(path).open("rb") as stream:
        raw = stream.read(MAX_FRAME + 1)
    if len(raw) > MAX_FRAME:
        raise ValueError("oversized listener record")
    data = json.loads(raw.decode("utf8"))
    if not isinstance(data, dict):
        raise ValueError("invalid listener record")
    if expected is not None and data.get("installation_id") != expected:
        raise ValueError("wrong or unidentified NX installation")
    key = bytes.fromhex(data["secret"])
    if len(key) != 32:
        raise ValueError("invalid key")
    return data, key, hashlib.sha256(raw).hexdigest()


def pin(path, expected):
    """Identify one listener lifetime without returning its connection details."""
    if not expected:
        raise ValueError("installation required")
    return _endpoint(path, expected)[2]


def query(path, name, expected=None, *, pinned=None):
    # Check and use a single read even if a Journal restarts at this instant.
    data, key, digest = _endpoint(path, expected)
    if pinned is not None and (not expected or pinned != digest):
        raise ValueError("listener changed; refresh tools")
    with socket.create_connection((HOST, int(data["port"])), timeout=3) as sock:
        challenge = read_exact(sock, 32, time.monotonic() + 3)
        request = secrets.token_hex(16)
        transmit(sock, key, b"query" + challenge, {"id": request, "method": name})
        reply = receive(sock, key, b"reply" + challenge + request.encode())
        if reply.get("id") != request:
            raise ValueError("response mismatch")
        return reply


def host(path, dispatch, seconds=30, stop=None, installation_id=None):
    """Runs on the caller thread. No shared worker or persistent listener."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    key = secrets.token_bytes(32)
    with socket.socket() as listener:
        listener.bind((HOST, 0))
        listener.listen(3)
        record = json.dumps(
            {
                "port": listener.getsockname()[1],
                "secret": key.hex(),
                "installation_id": installation_id,
            }
        )
        fd = os.open(str(path), os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        try:
            with os.fdopen(fd, "w") as info:
                info.write(record)
            deadline = time.monotonic() + seconds
            while time.monotonic() < deadline and not (stop and stop.is_set()):
                listener.settimeout(min(0.2, max(0.01, deadline - time.monotonic())))
                try:
                    client, _ = listener.accept()
                except socket.timeout:  # noqa: UP041 - NX Python 3.7
                    continue
                with client:
                    try:
                        client.settimeout(3)
                        nonce = secrets.token_bytes(32)
                        client.sendall(nonce)
                        req = receive(client, key, b"query" + nonce)
                        rid = req.get("id")
                        if (
                            set(req) != {"method", "id"}
                            or not isinstance(rid, str)
                            or len(rid) != 32
                            or not rid.isascii()
                        ):
                            continue
                        try:
                            result = dispatch(req["method"])
                            reply = {"id": rid, "result": result}
                        except Exception as exc:  # noqa: BLE001 - redact NX exception details
                            reply = {"id": rid, "error": type(exc).__name__}
                        transmit(client, key, b"reply" + nonce + rid.encode(), reply)
                        if (
                            req["method"] in ("nx_part_info", "nx_release")
                            and "result" in reply
                        ):
                            return
                    except (OSError, EOFError, ValueError, TypeError, RecursionError):
                        continue
        finally:
            if path.exists() and path.read_text(encoding="utf8") == record:
                path.unlink()
