"""Local MCP profile repair. Never execute entries from the input profile."""

import hashlib
import json
import os
import re
import stat
import tempfile
from decimal import Decimal
from pathlib import Path

from doctor import unique_object

LIMIT = 1024 * 1024


def digest(data):
    return hashlib.sha256(data).digest()


def target(path):
    if path.suffix.lower() != ".json" or path.is_symlink():
        raise ValueError("expected a local JSON file")
    return path.resolve(strict=True)


def read(path, limit=LIMIT):
    info = path.lstat()
    if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
        raise ValueError("expected a regular, unlinked profile")
    with path.open("rb") as stream:
        data = stream.read(limit + 1)
    if len(data) > limit:
        raise ValueError("profile too large")
    return data


def number(token):
    value = float(token)
    if not Decimal(token).is_finite() or Decimal(token) != Decimal(str(value)):
        raise ValueError("unsupported number")
    return value


def decode(data):
    try:
        obj = json.loads(
            data.decode("utf-8-sig"),
            object_pairs_hook=unique_object,
            parse_float=number,
            parse_constant=number,
        )
        if isinstance(obj, dict) and isinstance(obj.get("mcpServers"), dict):
            return obj
    except (ValueError, ArithmeticError, RecursionError):
        pass
    raise ValueError("invalid or unsupported mcpServers JSON")


def plan(path, generated):
    path = target(path)
    before = read(path)
    doc = decode(before)
    servers = doc["mcpServers"]
    add, change = [], []
    for name, entry in generated["mcpServers"].items():
        if name not in servers:
            add.append(name)
        elif servers[name] == entry:
            continue
        elif not isinstance(servers[name], dict) or servers[name].keys() - {
            "command",
            "args",
        }:
            raise ValueError(
                "custom fields in selected V2 entry, use a separate profile"
            )
        else:
            change.append(name)
        servers[name] = entry
    after = before
    if add or change:
        try:
            after = json.dumps(
                doc, ensure_ascii=False, allow_nan=False, separators=(",", ":")
            ).encode("utf8")
        except (RecursionError, ValueError):
            raise ValueError("cannot encode profile safely") from None
        if before.startswith(b"\xef\xbb\xbf"):
            after = b"\xef\xbb\xbf" + after
        if len(after) > LIMIT or decode(after) != doc:
            raise ValueError("merged profile exceeds limits")
    summary = {
        "status": "planned" if before != after else "unchanged",
        "add": sorted(add),
        "change": sorted(change),
        "untouched": len(servers) - len(add) - len(change),
    }
    return summary, (path, before, after)


def replace(path, old, new):
    fd, name = tempfile.mkstemp(dir=path.parent)
    temp = Path(name)
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(new)
            f.flush()
            os.fsync(f.fileno())
        if read(path) != old:
            raise ValueError("profile changed, refusing replacement")
        os.replace(temp, path)
    finally:
        temp.unlink(missing_ok=True)


def directory():
    folder = Path.home()
    for name in (".nxak-v2", "recovery"):
        folder = folder / name
        folder.mkdir(mode=0o700, exist_ok=True)
        info = folder.lstat()
        if (
            not stat.S_ISDIR(info.st_mode)
            or getattr(folder, "is_junction", lambda: False)()
        ):
            raise ValueError("unsafe recovery directory")
        if os.name == "posix" and (
            info.st_uid != os.getuid()
            or info.st_mode & (0o077 if name == "recovery" else 0o022)
        ):
            raise ValueError("check recovery directory permissions")
    return folder


def identity(path):
    return digest(os.fsencode(os.path.normcase(str(path))))


def snapshot(path, before, after):
    # Two fixed-width SHA-256 fields followed by the exact original bytes.
    payload = identity(path) + digest(after) + before
    key = digest(payload).hex()
    dest = directory() / key
    try:
        fd = os.open(
            dest,
            os.O_CREAT | os.O_EXCL | os.O_WRONLY | getattr(os, "O_BINARY", 0),
            0o600,
        )
    except FileExistsError:
        if read(dest, LIMIT + 64) != payload:
            raise ValueError("invalid existing backup")
    else:
        with os.fdopen(fd, "wb") as f:
            f.write(payload)
            f.flush()
            os.fsync(f.fileno())
    if read(dest, LIMIT + 64) != payload:
        raise ValueError("backup verification failed")
    return key


def rollback(path, key):
    if not re.fullmatch("[0-9a-f]{64}", key):
        raise ValueError("invalid backup id")
    path = target(path)
    payload = read(directory() / key, LIMIT + 64)
    if digest(payload).hex() != key or payload[:32] != identity(path):
        raise ValueError("backup damaged or wrong target")
    current = read(path)
    if digest(current) != payload[32:64]:
        raise ValueError("profile changed since repair, refusing rollback")
    before = payload[64:]
    decode(before)
    replace(path, current, before)
    if read(path) != before:
        raise ValueError("rollback readback failed")
    return {"status": "restored"}


def readback(path, after):
    actual = read(path)
    return actual == after and decode(actual) == decode(after)


def apply(summary, transaction):
    path, before, after = transaction
    if before == after:
        return
    summary["backup_id"] = snapshot(path, before, after)
    summary["status"] = "not_applied"
    replace(path, before, after)
    try:
        if readback(path, after):
            summary["status"] = "applied"
            return
    except (OSError, ValueError):
        pass
    summary["status"] = "recovery_required"
    rollback(path, summary["backup_id"])
    summary["status"] = "auto_restored"
    raise ValueError("repair verification failed, original restored")
