"""Validate structured drawing evidence and compare measured geometry (NX Python 3.7+).

The calling agent interprets the image. This module only validates the resulting
data and its provenance declarations. A passing target checks the envelope and,
when requested, the volume. It does not certify the feature layout or tolerances.
"""

import math
import re


_NAME = re.compile(r"[A-Za-z][A-Za-z0-9_]{0,31}")
_DRAWING = {"title", "units", "views", "dimensions", "assumptions", "unresolved"}


def _text(value, length, field, ascii_only=False):
    if (type(value) is not str or not 1 <= len(value) <= length or not value.strip()
            or not value.isprintable() or (ascii_only and not value.isascii())):
        raise ValueError("invalid " + field)


def _number(value, limit, field, positive=False):
    # Bounds also reject NaN, infinity and oversized integers before arithmetic.
    if (type(value) not in (int, float) or not -limit <= value <= limit
            or (positive and value <= 0)):
        raise ValueError("invalid " + field)
    return value


def validate_drawing(drawing):
    """Return an independent name->mm mapping. Block unresolved drawings."""
    if type(drawing) is not dict or drawing.keys() != _DRAWING or drawing["units"] != "mm":
        raise ValueError("expected a complete millimetre drawing")
    _text(drawing["title"], 64, "title", True)
    views = drawing["views"]
    if type(views) is not list or not 1 <= len(views) <= 16:
        raise ValueError("expected 1..16 views")
    for label in views:
        _text(label, 32, "view", True)
    if len({v.strip().lower() for v in views}) != len(views):
        raise ValueError("duplicate view")
    for field in ("assumptions", "unresolved"):
        notes = drawing[field]
        if type(notes) is not list or len(notes) > 8:
            raise ValueError("expected up to 8 notes in " + field)
        for note in notes:
            _text(note, 96, field)
    if drawing["unresolved"]:
        raise ValueError("unresolved drawing questions require clarification")

    dimensions = drawing["dimensions"]
    if type(dimensions) is not dict or not 1 <= len(dimensions) <= 128:
        raise ValueError("expected 1..128 named dimensions")
    values = {}
    for name, entry in dimensions.items():
        if type(name) is not str or not _NAME.fullmatch(name) or name == "pi":
            raise ValueError("invalid or reserved dimension name")
        if type(entry) is not dict or entry.keys() != {"mm", "view", "source"}:
            raise ValueError("expected mm, view and source for " + name)
        if entry["view"] not in views:
            raise ValueError("unknown view for " + name)
        source = entry["source"]
        if source not in ("marked", "derived", "estimated"):
            raise ValueError("unknown source for " + name)
        if source == "estimated" and not drawing["assumptions"]:
            raise ValueError("estimated dimension needs an assumption: " + name)
        values[name] = _number(entry["mm"], 10000, "dimension " + name)
    return values


def check_target(target, actual=None):
    """Validate XYZ spans in mm and optional volume in mm^3, then check NX readings."""
    if (type(target) is not dict or target.keys() not in
            ({"size_mm"}, {"size_mm", "volume_mm3"})):
        raise ValueError("expected size_mm and optional volume_mm3")
    size = target["size_mm"]
    if type(size) is not list or len(size) != 3:
        raise ValueError("expected XYZ size_mm")
    for v in size:
        _number(v, 20000, "size_mm", positive=True)
    volume = None
    if "volume_mm3" in target:
        box_volume = size[0] * size[1] * size[2]
        volume = _number(target["volume_mm3"], box_volume * (1 + 1e-12),
                         "volume_mm3", positive=True)
    if actual is None:
        return
    bounds = actual.get("bounds_mm") if type(actual) is dict else None
    if type(bounds) is not list or len(bounds) != 6:
        raise ValueError("expected six measured bounds_mm")
    for v in bounds:
        _number(v, 30000.01, "measured bound")
    for i, axis in enumerate("XYZ"):
        span = bounds[i+3] - bounds[i]
        # Allow only round-off at the 0.01 mm boundary, not a relative size error.
        if span <= 0 or abs(span-size[i]) > .01 + 1e-11:
            raise ValueError("measured " + axis + " span differs from target")
    if volume is not None or "volume_mm3" in actual:
        measured = _number(actual.get("volume_mm3"), 20001**3, "measured volume", positive=True)
        if volume is not None and not math.isclose(measured, volume, rel_tol=1e-5):
            raise ValueError("measured volume differs from target")
