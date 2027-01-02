# SPDX-License-Identifier: LicenseRef-NXAK-Personal-1.1
"""Check declared horizontal plane levels in an authenticated survey_job measurement.

The caller binds the survey to the reopened artifact. Passing proves presence
at the specified Z levels only, not XY extent, feature identity or completeness.
"""
import math
import re
from fractions import Fraction

_EPS = 1e-7  # mm, internal consistency and grouping only; never widen a tolerance


def _number(x):
    return type(x) in (int, float) and -4e6 <= x <= 4e6


def _exact(x):
    return Fraction(str(x))


def validate(levels):
    """Check distinct IDs and disjoint closed tolerance bands. Preserve order."""
    if type(levels) is not list or not 1 <= len(levels) <= 32:
        raise ValueError("expected 1..32 plane levels")
    ids, bands = set(), []
    for row in levels:
        if (type(row) is not dict or set(row) != {"id", "z_mm", "tolerance_mm", "estimated"}
                or type(row["id"]) is not str or not re.fullmatch(r"\w[\w.:-]{0,63}", row["id"])
                or row["id"] in ids or row["estimated"] is not False
                or not _number(row["z_mm"]) or not _number(row["tolerance_mm"])
                or not 0 < row["tolerance_mm"] <= .25):
            raise ValueError("expected unique measured level and tolerance in (0,0.25] mm")
        ids.add(row["id"])
        z, tol = _exact(row["z_mm"]), _exact(row["tolerance_mm"])
        bands.append((z-tol, z+tol))
    bands.sort()
    if any(b[0] <= a[1] for a, b in zip(bands, bands[1:])):
        raise ValueError("overlapping plane levels")
    return [dict(row) for row in levels]


def _vector(v, size):
    if type(v) is not list or len(v) != size or not all(map(_number, v)):
        raise ValueError("invalid survey vector")
    return v


def _bounds(v):
    b = _vector(v, 6)
    if any(b[i] > b[i+3] for i in range(3)):
        raise ValueError("inverted survey bounds")
    return b


def _planes(m):
    if (type(m) is not dict or m.get("units") != "mm"
            or type(m.get("body_count")) is not int or m["body_count"] != 1
            or type(m.get("consistency_faults")) is not int or m["consistency_faults"] != 0
            or type(m.get("faces")) is not list or not 1 <= len(m["faces"]) <= 1000):
        raise ValueError("expected a consistent single metric body")
    body = _bounds(m.get("bounds_mm"))
    if any(body[i] == body[i+3] for i in range(3)):
        raise ValueError("degenerate body")
    planes = []
    for f in m["faces"]:
        if (type(f) is not dict or type(f.get("kind")) is not str
                or type(f.get("uf_type")) is not int or (f["kind"] == "Planar") != (f["uf_type"] == 22)):
            raise ValueError("inconsistent survey face")
        if f["kind"] != "Planar":
            continue
        x, y, z = _vector(f.get("axis"), 3)
        p = _vector(f.get("point"), 3)
        b = _bounds(f.get("bounds"))
        if (type(f.get("sign")) is not int or f["sign"] not in (-1, 1)
                or abs(x*x+y*y+z*z-1) > 1e-8
                or any(b[i] < body[i]-_EPS or b[i+3] > body[i+3]+_EPS for i in range(3))):
            raise ValueError("invalid planar face orientation or bounds")
        if math.hypot(x, y) > 1e-9:
            if b[2] == b[5]:
                raise ValueError("nonhorizontal normal on horizontal plane")
            continue
        if (b[0] == b[3] or b[1] == b[4] or b[5]-b[2] > _EPS
                or max(abs(p[2]-b[2]), abs(p[2]-b[5])) > _EPS):
            raise ValueError("inconsistent horizontal plane")
        planes.append((p[2], b[2], b[5]))
    groups = []
    for plane in sorted(planes):
        if not groups or plane[0]-groups[-1][0][0] > _EPS:
            groups.append([])
        groups[-1].append(plane)
    return groups


def verify(levels, measurements):
    """Reject malformed evidence. Match each requested height to a unique group."""
    targets = validate(levels)
    groups = []
    for g in _planes(measurements):
        groups.append((_exact(min(min(p) for p in g)), _exact(max(max(p) for p in g)), g))
    issues, matches = [], []
    for row in targets:
        z, tol = _exact(row["z_mm"]), _exact(row["tolerance_mm"])
        candidates = [(lo, hi, g) for lo, hi, g in groups if lo <= z+tol and hi >= z-tol]
        if len(candidates) != 1:
            issues.append(dict(id=row["id"], code="ambiguous_level" if candidates else "missing_level"))
            continue
        lo, hi, g = candidates[0]
        error = max(abs(lo-z), abs(hi-z))
        if error > tol:
            issues.append(dict(id=row["id"], code="level_out_of_tolerance"))
            continue
        matches.append(dict(id=row["id"], z_mm=g[0][0], face_count=len(g), max_error_mm=float(error)))
    return dict(verified=not issues, issues=issues, matches=matches)
