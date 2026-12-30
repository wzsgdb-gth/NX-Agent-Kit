"""Local compatibility observations. A checksum detects damage, not authorization."""
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import tempfile


_ENGINES = ("background", "front_host", "interactive")
_SCHEMA = "nxak.compat/1"
_LIMIT = 65536


def _target(store, fingerprint, engine):
    if (type(fingerprint) is not str or not re.fullmatch("[0-9a-f]{64}", fingerprint)
            or type(engine) is not str or engine not in _ENGINES):
        raise ValueError("invalid compatibility key")
    return Path(store) / (engine + "-" + fingerprint + ".json")


def _local(folder):
    if (not folder.is_absolute() or ".." in folder.parts or str(folder).startswith(("//", "\\"))
            or ":" in str(folder)[len(folder.drive):]):
        raise ValueError("expected absolute local directory")
    if os.name == "nt":
        import ctypes
        if ctypes.windll.kernel32.GetDriveTypeW(folder.anchor) not in (2, 3, 5, 6):
            raise ValueError("expected local drive")
    for path in (*reversed(folder.parents), folder):
        try:
            info = path.lstat()
        except FileNotFoundError:
            return
        if not stat.S_ISDIR(info.st_mode) or _redirected(info):
            raise ValueError("invalid store directory")


def _redirected(info):
    return getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT


def _encode(data):
    return json.dumps(data, sort_keys=True, ensure_ascii=False,
                      allow_nan=False, separators=(",", ":")).encode("utf-8")


def _seal(data):
    digest = hashlib.sha256(_encode(data)).hexdigest()
    return _encode(dict(data, checksum=digest))


def _view(data):
    return {k: data[k] for k in ("status", "evidence", "checked_at")}


def record(store: Path, fingerprint: str, engine: str, passed: bool, evidence: dict):
    """Publish a complete observation by replacing this key's previous result."""
    path = _target(store, fingerprint, engine)
    if type(passed) is not bool or type(evidence) is not dict:
        raise ValueError("invalid observation")
    data = dict(schema=_SCHEMA, fingerprint=fingerprint, engine=engine,
                checked_at=datetime.now(timezone.utc).isoformat(), evidence=evidence,
                status="passed" if passed else "failed")
    try:
        raw = _seal(data)
        if len(raw) > _LIMIT or json.loads(raw)["evidence"] != evidence:
            raise ValueError
    except (TypeError, ValueError, RecursionError, OverflowError):
        raise ValueError("invalid evidence") from None
    _local(path.parent)
    path.parent.mkdir(parents=True, exist_ok=True)
    _local(path.parent)
    tmp = None
    try:
        with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as stream:
            tmp = Path(stream.name)
            stream.write(raw)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(tmp, path)
        tmp = None
    finally:
        if tmp is not None:
            tmp.unlink(missing_ok=True)
    return _view(data)


def lookup(store: Path, fingerprint: str, engine: str):
    """Missing, unreadable, altered or incompatible observations are unknown."""
    path = _target(store, fingerprint, engine)
    try:
        _local(path.parent)
        info = path.lstat()
        if (not stat.S_ISREG(info.st_mode) or _redirected(info)
                or info.st_nlink != 1 or not 0 < info.st_size <= _LIMIT):
            raise ValueError
        with path.open("rb") as stream:
            live = os.fstat(stream.fileno())
            if live.st_nlink != 1 or not os.path.samestat(info, live):
                raise ValueError
            raw = stream.read(_LIMIT + 1)
        if len(raw) != info.st_size:
            raise ValueError
        data = json.loads(raw.decode("utf-8"))
        if type(data) is not dict or set(data) != {
            "schema", "fingerprint", "engine", "status", "evidence", "checked_at", "checksum"
        }:
            raise ValueError
        del data["checksum"]
        # Byte equality also rejects duplicate keys, noncanonical JSON and trailing data.
        if (data["schema"] != _SCHEMA or data["fingerprint"] != fingerprint
                or data["engine"] != engine or data["status"] not in ("passed", "failed")
                or type(data["evidence"]) is not dict or _seal(data) != raw):
            raise ValueError
        stamp = datetime.fromisoformat(data["checked_at"])
        if stamp.tzinfo != timezone.utc or stamp.isoformat() != data["checked_at"]:
            raise ValueError
        return _view(data)
    except (OSError, TypeError, ValueError, RecursionError, OverflowError):
        return dict(status="unknown", evidence=None, checked_at=None)
