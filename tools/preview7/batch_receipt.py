"""Offline, read-only checks for completed or deliberately stopped V2 batch runs."""
import hashlib
import json
import os
from pathlib import Path
import re
import stat


_SHAPES = frozenset("box sphere cylinder cone shaft tube vpulley flange plate extrude revolve arc_extrude".split())
_LIMIT = 32768


def _hex(text, size):
    return type(text) is str and len(text) == size and re.fullmatch("[0-9a-f]+", text)


def _unique(pairs):
    data = dict(pairs)
    if len(data) != len(pairs):
        raise ValueError("duplicate fields")
    return data


def _stamp(info):
    if (not stat.S_ISREG(info.st_mode) or info.st_nlink != 1
            or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT):
        raise ValueError("unsafe batch file")
    return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns


def _identity(path):
    if path.drive.startswith("\\\\") or path.resolve(strict=True) != path:
        raise ValueError("redirected batch file")
    return _stamp(path.lstat())


def _read(path, observed, *, artifact=False):
    before = _identity(path)
    if not before[2] or (not artifact and before[2] > _LIMIT):
        raise ValueError("invalid file size")
    with path.open("rb") as stream:
        # Windows path and handle timestamps may use different precision.
        # Compare time only across the two path-based observations.
        if _stamp(os.fstat(stream.fileno()))[:3] != before[:3]:
            raise ValueError("file changed")
        if artifact:
            result = hashlib.file_digest(stream, "sha256").hexdigest()
        else:
            raw = stream.read(_LIMIT + 1)
            if len(raw) != before[2]:
                raise ValueError("record changed")
            result = json.loads(raw.decode("utf8"), object_pairs_hook=_unique)
            if type(result) is not dict:
                raise ValueError("expected object")
            json.dumps(result, allow_nan=False)
    observed[path] = before
    return result


def _stop(path):
    try:
        path.lstat()
    except FileNotFoundError:
        return None
    return _identity(path)


def read_batch(fingerprint, expected_shapes: list[str], stopped=False) -> list[dict]:
    """Require a complete shape plan, including jobs skipped after a stop."""
    if (not _hex(fingerprint, 64) or type(stopped) is not bool
            or type(expected_shapes) is not list or not 1 <= len(expected_shapes) <= 12
            or any(type(shape) is not str or shape not in _SHAPES for shape in expected_shapes)
            or (stopped and len(expected_shapes) < 2)):
        raise ValueError("invalid batch request")
    try:
        base = Path.home() / ".nxak-v2"
        folder = base / "batches" / fingerprint
        observed = {}
        progress = _read(folder / "progress.json", observed)
        marker = _stop(folder / "stop")
        jobs = progress["jobs"]
        if (set(progress) != {"fingerprint", "state", "count", "jobs"}
                or progress["fingerprint"] != fingerprint
                or progress["state"] != ("stopped" if stopped else "completed")
                or (marker is not None) != stopped
                or type(progress["count"]) is not int or progress["count"] != len(expected_shapes)
                or type(jobs) is not list or len(jobs) != (1 if stopped else len(expected_shapes))):
            raise ValueError("incomplete or mismatched batch")
        ids = set()
        rows = []
        for index, job in enumerate(jobs, 1):
            shape = expected_shapes[index-1]
            if type(job) is not dict or set(job) != {"index", "shape", "state", "task_id", "artifact_sha256"}:
                raise ValueError("incomplete job evidence")
            key, digest = job["task_id"], job["artifact_sha256"]
            if (type(job["index"]) is not int or job["index"] != index or job["shape"] != shape
                    or job["state"] != "completed" or not _hex(key, 32) or key in ids
                    or not _hex(digest, 64)):
                raise ValueError("job mismatch")
            ids.add(key)
            directory = base / "jobs" / key
            status = _read(directory / "status.json", observed)
            if (status["state"] != "completed" or status["shape"] != shape
                    or status.get("task_id", key) != key or status["artifact_sha256"] != digest):
                raise ValueError("status mismatch")
            source = directory / ("block.prt" if shape == "box" else "model.prt")
            if _read(source, observed, artifact=True) != digest:
                raise ValueError("artifact mismatch")
            rows.append(dict(shape=shape, task_id=key, artifact_sha256=digest))
        if (any(_identity(path) != stamp for path, stamp in observed.items())
                or _stop(folder / "stop") != marker):
            raise ValueError("batch changed during verification")
        return rows
    except (OSError, KeyError, TypeError, RuntimeError, OverflowError) as exc:
        raise ValueError("invalid batch evidence") from exc
