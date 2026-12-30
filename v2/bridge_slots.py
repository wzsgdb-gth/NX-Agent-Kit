"""Bounded local rebuild locations and their build markers. No DLL loading."""
import json
import os
from pathlib import Path
import re

from resident import build_key, candidates

MARKER = "slot.json"
_PREFIX = {"readonly": "ro", "preview": "pv"}


def _digest(value):
    if type(value) is not str or not re.fullmatch("[0-9a-f]{64}", value):
        raise ValueError("invalid digest")
    return value


def _fields(route):
    if (type(route) is not dict or route.get("channel") not in ("readonly", "preview")
            or type(route.get("installation")) is not dict):
        raise ValueError("invalid bridge route")
    return dict(protocol="nxak.bridge-slot/1", channel=route["channel"],
                build_key=_digest(route.get("build_key")),
                fingerprint=_digest(route["installation"].get("fingerprint")))


def locations(store: Path, route: dict) -> list[Path]:
    """List eight direct children. Short prefixes are hints, never identity checks."""
    fields = _fields(route)
    try:
        candidates._local(store)
    except (OSError, RuntimeError, ValueError):
        raise ValueError("invalid bridge store") from None
    prefix = _PREFIX[fields["channel"]] + "-" + fields["build_key"][:16]
    return [store / (prefix + "-" + str(i)) for i in range(1, 9)]


def _marker(folder, route):
    if not isinstance(folder, Path) or folder not in locations(folder.parent, route):
        raise ValueError("wrong slot")
    candidates._local(folder)
    return folder / MARKER


def seal(folder: Path, route: dict, sha256: str) -> None:
    """Mark a build already verified by the caller. Never replace an occupied marker."""
    fields = dict(_fields(route), dll_sha256=_digest(sha256))
    raw = json.dumps(fields, sort_keys=True, separators=(",", ":")).encode("ascii")
    try:
        path = _marker(folder, route)
        with path.open("xb") as out:
            out.write(raw)
            out.flush()
            os.fsync(out.fileno())
        if read(folder, route) != sha256:
            raise ValueError()
    except (OSError, ValueError, RuntimeError):
        raise ValueError("cannot seal bridge slot") from None


def read(folder: Path, route: dict) -> str:
    """Match the complete build and installation identities before returning a digest."""
    try:
        path = _marker(folder, route)
        stamp = build_key._stamp(path)
        if stamp[2] > 1024:
            raise ValueError()
        with path.open("rb") as stream:
            info = os.fstat(stream.fileno())
            if (info.st_dev, info.st_ino, info.st_size, info.st_nlink) != stamp[:4]:
                raise ValueError()
            raw = stream.read(1025)
        if len(raw) != stamp[2] or build_key._stamp(path) != stamp:
            raise ValueError()
        data = json.loads(raw.decode("utf8"), object_pairs_hook=candidates._unique)
        if type(data) is not dict:
            raise ValueError()
        digest = _digest(data.get("dll_sha256"))
        if data != dict(_fields(route), dll_sha256=digest):
            raise ValueError()
        return digest
    except (OSError, ValueError, RuntimeError, TypeError, OverflowError):
        raise ValueError("invalid bridge slot") from None
