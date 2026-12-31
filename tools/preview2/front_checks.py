"""Pure checks for one fixed flange or shaft preview on a live P9 test part."""
import math
import re

if __package__:
    from . import hole_check
else:
    import hole_check


_SHAFT_MM = {"segments": [{"d": 20, "l": 10}, {"d": 12, "l": 20}]}
_FIXED_MM = dict(od=80, id=30, h=10, pcd=60, hole_d=8, count=4)


_STATUS = frozenset("connected work_part session_pid work_part_tag writer seq locked remaining bodies undo preview_only hole_measurement".split())


def _int(value, lo, hi):
    return type(value) is int and lo <= value <= hi


def _tag(value):
    return (type(value) is str and re.fullmatch("[1-9][0-9]{0,19}", value) is not None
            and int(value) < 2**64)


def _status(data):
    if (type(data) is not dict or set(data) not in (_STATUS, _STATUS | {"shaft_measurement"})
            or data.get("shaft_measurement", True) is not True
            or data["connected"] is not True or data["work_part"] is not True
            or data["hole_measurement"] is not True
            or data["preview_only"] is not True or data["writer"] != "p9-v2" or data["locked"] is not False
            or data["undo"] is not False or not _int(data["bodies"], 0, 0)
            or not _int(data["session_pid"], 1, 2**31-1)
            or not _tag(data["work_part_tag"]) or not _int(data["seq"], 0, 255)
            or not _int(data["remaining"], 0, 150)):
        raise ValueError("invalid_writer_status")


def validate_before(status, *, shaft=False):
    """Require fresh status from the selected Writer, never an archived grant."""
    _status(status)
    if type(shaft) is not bool or (shaft and status.get("shaft_measurement") is not True):
        raise ValueError("shaft_preview_required")
    # Processing sequence 255 disposes the writer, precluding a final heartbeat.
    if status["remaining"] < 1 or status["seq"] >= 255:
        raise ValueError("insufficient_grant")


def validate_after(before, after):
    """One consumed attempt, same part, no bodies or eligible retained undo."""
    validate_before(before)
    _status(after)
    if (before.get("shaft_measurement") != after.get("shaft_measurement")
            or before["session_pid"] != after["session_pid"]
            or before["work_part_tag"] != after["work_part_tag"]
            or after["seq"] != before["seq"] + 1
            or after["remaining"] != before["remaining"] - 1):
        raise ValueError("writer_changed")


def _finite(value):
    if type(value) not in (float, int):
        return False
    try:
        return math.isfinite(value)
    except OverflowError:
        return False


def _bounds(values):
    return (type(values) is list and len(values) == 6
            and all(_finite(v) for v in values)
            and all(values[i] < values[i+3] for i in range(3)))


def measurement(reply, key, seq, expected, *, shape="flange"):
    """Validate the flat Writer.recover response and drop all transient tags."""
    if (type(key) is not str or not re.fullmatch("[0-9a-f]{32}", key)
            or not _int(seq, 0, 254)
            or type(reply) is not dict or set(reply) != {"id", "seq", "state", "bodies", "steps"}
            or reply["id"] != key or not _int(reply["seq"], seq, seq)
            or reply["state"] != "rolled_back_preview" or not _int(reply["bodies"], 0, 0)
            or type(reply["steps"]) is not list or len(reply["steps"]) != 1):
        raise ValueError("invalid_preview_receipt")
    step = reply["steps"][0]
    if (type(step) is not dict or set(step) != {"shape", "tag", "bounds_mm", "volume_mm3", "cylinders"}
            or shape not in ("flange", "shaft") or step["shape"] != shape
            or not _tag(step["tag"]) or type(expected) is not dict):
        raise ValueError("invalid_preview_step")
    bounds, volume = step["bounds_mm"], step["volume_mm3"]
    target, predicted = expected.get("bounds_mm"), expected.get("volume_mm3")
    if (not _bounds(bounds) or not _bounds(target)
            or any(abs(a-b) > 0.001 for a,b in zip(bounds, target))
            or not _finite(volume) or not _finite(predicted)
            or predicted <= 0 or volume <= 0 or abs(volume-predicted) > predicted * 0.001):
        raise ValueError("geometry_mismatch")
    if shape == "shaft":
        if __package__:
            from . import shaft_spec
        else:
            import shaft_spec
        shaft_spec.verify(step["cylinders"], _SHAFT_MM)
    else:
        hole_check.verify(step["cylinders"], _FIXED_MM)
    return {"bounds_mm": bounds.copy(), "volume_mm3": volume,
            "cylinders": [row.copy() for row in step["cylinders"]]}
