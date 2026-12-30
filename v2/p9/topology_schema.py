"""Validate a single-solid topology snapshot before selection."""

import math
import re


MAX_FACES = 2000
MAX_EDGES = 6000
MAX_REFERENCES = 24000

_ROOT = {"schema", "units", "bounds_mm", "faces", "edges"}
_EDGE = {"id", "kind", "bounds_mm"}
_FACE = _EDGE | {"edge_ids"}
_CYLINDER = _FACE | {"axis", "radius_mm", "internal"}


def _number(value):
    if type(value) not in (int, float):
        raise ValueError("Expected a number")
    try:
        if math.isfinite(value):
            return value
    except OverflowError:
        pass
    raise ValueError("Expected a finite number")


def axis_length(axis):
    # Python 3.7 only has two-argument hypot. Keep the same evaluation order
    # in both runtimes, scaling first to avoid overflow in the squared terms.
    x, y, z = (float(_number(v)) for v in axis)
    scale = max(abs(x), abs(y), abs(z))
    if not scale:
        raise ValueError("Invalid cylinder axis")
    x, y, z = x / scale, y / scale, z / scale
    length = scale * math.sqrt(x*x + y*y + z*z)
    if not math.isfinite(length):
        raise ValueError("Invalid cylinder axis")
    return length


def _bounds(values, *, solid=False):
    if type(values) is not list or len(values) != 6:
        raise ValueError("Expected six bounding coordinates")
    for value in values:
        _number(value)
    for low, high in zip(values[:3], values[3:]):
        if low > high or (solid and low == high):
            raise ValueError("Invalid bounding interval")


def _identifier(value, prefix):
    if type(value) is not str or not re.fullmatch(prefix + r"[1-9][0-9]*", value):
        raise ValueError("Invalid topology ID")
    return value


def _entity(row, *, face):
    if type(row) is not dict:
        raise ValueError("Expected a topology record")
    kind = row.get("kind")
    allowed = ("plane", "cylinder", "cone", "other") if face else ("line", "circle", "other")
    if type(kind) is not str or kind not in allowed:
        raise ValueError("Unsupported geometry type")
    fields = _CYLINDER if kind == "cylinder" else (_FACE if face else _EDGE)
    if row.keys() != fields:
        raise ValueError("Unexpected or missing topology fields")
    _bounds(row["bounds_mm"])
    if kind == "cylinder":
        axis = row["axis"]
        if type(axis) is not list or len(axis) != 3:
            raise ValueError("Expected a three-component axis")
        axis_length(axis)
        if _number(row["radius_mm"]) <= 0 or type(row["internal"]) is not bool:
            raise ValueError("Invalid cylinder radius or orientation")
    return _identifier(row["id"], "f" if face else "e")


def validate_snapshot(snapshot):
    """Return the input unchanged. Reject invalid or incomplete adjacency with ValueError."""
    if type(snapshot) is not dict or snapshot.keys() != _ROOT:
        raise ValueError("Expected a topology snapshot")
    if type(snapshot["schema"]) is not int or snapshot["schema"] != 1:
        raise ValueError("Expected topology schema 1")
    if type(snapshot["units"]) is not str or snapshot["units"] != "mm":
        raise ValueError("Expected millimeters")
    _bounds(snapshot["bounds_mm"], solid=True)
    faces, edges = snapshot["faces"], snapshot["edges"]
    if type(faces) is not list or not 1 <= len(faces) <= MAX_FACES:
        raise ValueError("Invalid face count")
    if type(edges) is not list or len(edges) > MAX_EDGES:
        raise ValueError("Invalid edge count")

    edge_ids = {_entity(edge, face=False) for edge in edges}
    if len(edge_ids) != len(edges):
        raise ValueError("Duplicate edge ID")
    face_ids = set()
    referenced = set()
    remaining = MAX_REFERENCES
    for face in faces:
        name = _entity(face, face=True)
        if name in face_ids:
            raise ValueError("Duplicate face ID")
        face_ids.add(name)
        refs = face["edge_ids"]
        if type(refs) is not list or len(refs) > remaining:
            raise ValueError("Invalid edge reference list or reference limit exceeded")
        remaining -= len(refs)
        local = {_identifier(ref, "e") for ref in refs}
        if len(local) != len(refs) or not local <= edge_ids:
            raise ValueError("Duplicate or unknown face edge")
        referenced.update(local)
    if referenced != edge_ids:
        raise ValueError("Unreferenced edge")
    return snapshot
