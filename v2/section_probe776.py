# SPDX-License-Identifier: LicenseRef-NXAK-Personal-1.1
"""Read-only, bidirectional UF ray sections of one displayed metric solid.

Rows describe measured material along sampled lines, not a reconstruction
between samples. error_mm measures ray agreement and line residual only;
it is not an accuracy guarantee on NX geometry or omitted features.
"""
import math

import solid_ops


_TOL = .0001
_MAX_ROWS = 64
_MAX_HITS = 64
_MAX_INTERVALS = 512
_REASONS = {"hit_limit", "interval_limit", "invalid_hit", "tangent_or_boundary",
            "ray_disagreement", "containment_mismatch", "unresolved_gap"}


def _dot(a, b):
    return sum(x*y for x, y in zip(a, b))


def _sub(a, b):
    return [x-y for x, y in zip(a, b)]


def _at(point, axis, distance):
    return [x+y*distance for x, y in zip(point, axis)]


def validate(spec):
    """Each sampled line is origin + offset*up + t*axis. Signed t is in mm."""
    if type(spec) is not dict or set(spec) != {"origin", "axis", "up", "offsets"}:
        raise ValueError("expected origin, axis, up, offsets")
    axis = solid_ops.axis(spec["axis"])
    up = solid_ops.axis(spec["up"])
    if abs(_dot(axis, up)) > 1e-9:
        raise ValueError("expected perpendicular section directions")
    offsets = spec["offsets"]
    if type(offsets) is not list or not 1 <= len(offsets) <= _MAX_ROWS:
        raise ValueError("expected 1..64 section offsets")
    values = [float(solid_ops.scalar(x)) for x in offsets]
    if len(set(values)) != len(values):
        raise ValueError("duplicate section offsets")
    return dict(origin=solid_ops.vector(spec["origin"]), axis=axis, up=up, offsets=values)


class _Ambiguous(Exception):
    pass


def _bounds(uf, tag):
    bounds = list(uf.ModlGeneral.AskBoundingBox(tag))
    if (len(bounds) != 6 or not all(-1e6 <= x <= 1e6 for x in bounds)
            or any(bounds[k] >= bounds[k+3] for k in range(3))):
        raise ValueError("unsupported solid bounds")
    return bounds


def _trace(m, tag, base, axis, start, sign):
    transform = [float(i%5 == 0) for i in range(16)]
    n, hits = m.TraceARay(1, [tag], _at(base, axis, start), [sign*x for x in axis],
                          transform, _MAX_HITS+1)
    if n > _MAX_HITS:
        raise _Ambiguous("hit_limit")
    if n != len(hits or []):
        raise _Ambiguous("invalid_hit")
    distances = []
    error = 0.
    for hit in hits or []:
        pt, normal = hit.HitPoint, hit.HitNormal
        if (hit.HitBody != tag or len(pt) != 3 or len(normal) != 3
                or not all(math.isfinite(x) for x in list(pt)+list(normal))):
            raise _Ambiguous("invalid_hit")
        t = _dot(_sub(pt, base), axis)
        if not -4e6 <= t <= 4e6 or sign*(t-start) < 0:
            raise _Ambiguous("invalid_hit")
        if abs(_dot(axis, normal)) <= 1e-7:
            raise _Ambiguous("tangent_or_boundary")
        residual = _sub(pt, _at(base, axis, t))
        error = max(error, math.sqrt(_dot(residual, residual)))
        distances.append(t)
    return sorted(distances), error


def _row(m, tag, base, axis, bounds, budget):
    # Start on opposite sides, beyond the projected body bounding box.
    low, high = 0., 0.
    for i, v in enumerate(axis):
        a, b = (bounds[i]-base[i])*v, (bounds[i+3]-base[i])*v
        low += min(a, b)
        high += max(a, b)
    low -= 1.
    high += 1.
    forward, e1 = _trace(m, tag, base, axis, low, 1)
    reverse, e2 = _trace(m, tag, base, axis, high, -1)
    if len(forward) != len(reverse):
        raise _Ambiguous("ray_disagreement")
    error = max([e1, e2]+[abs(a-b) for a, b in zip(forward, reverse)])
    if error > _TOL:
        raise _Ambiguous("ray_disagreement")
    if len(forward)%2:
        raise _Ambiguous("tangent_or_boundary")
    if len(forward)//2 > budget:
        raise _Ambiguous("interval_limit")
    coords = [low]+[(a+b)/2 for a, b in zip(forward, reverse)]+[high]
    intervals = []
    for index, (a, b) in enumerate(zip(coords, coords[1:])):
        if b-a <= 2*_TOL:
            raise _Ambiguous("unresolved_gap")
        if index and m.AskPointContainment(_at(base, axis, a), tag) != 3:
            raise _Ambiguous("containment_mismatch")
        state = m.AskPointContainment(_at(base, axis, (a+b)/2), tag)
        if state == 3:
            raise _Ambiguous("tangent_or_boundary")
        if state != (1 if index%2 else 2):
            raise _Ambiguous("containment_mismatch")
        if index%2:
            intervals.append([a, b])
    return intervals, error


def extract(nx, session, spec):
    p = validate(spec)
    part, display = session.Parts.Work, session.Parts.Display
    if (not part or not display or part.Tag != display.Tag or part.ComponentAssembly.RootComponent
            or part.PartUnits != nx.BasePart.Units.Millimeters):
        raise ValueError("expected a standalone displayed metric part")
    bodies = list(part.Bodies)
    if len(bodies) != 1 or not bodies[0].IsSolidBody:
        raise ValueError("expected one solid")
    tag = bodies[0].Tag
    uf = nx.UF.UFSession.GetUFSession()
    bounds = _bounds(uf, tag)
    rows, errors = [], []
    budget = _MAX_INTERVALS
    for offset in p["offsets"]:
        base = _at(p["origin"], p["up"], offset)
        try:
            intervals, error = _row(uf.Modeling, tag, base, p["axis"], bounds, budget)
        except _Ambiguous as exc:
            rows.append(dict(offset=offset, intervals=[], uncertain=True, reason=str(exc), error_mm=None))
        else:
            rows.append(dict(offset=offset, intervals=intervals, uncertain=False, reason="", error_mm=error))
            errors.append(error)
            budget -= len(intervals)
    if (not session.Parts.Work or session.Parts.Work.Tag != part.Tag or not session.Parts.Display
            or session.Parts.Display.Tag != part.Tag or [b.Tag for b in part.Bodies] != [tag]):
        raise RuntimeError("section work part changed")
    report = dict(method="uf_trace_bidirectional", units="mm", spec=p, rows=rows,
                  uncertain=len(errors) != len(rows), max_error_mm=max(errors, default=None),
                  tolerance_mm=_TOL)
    verify_report(p, report)
    return report


def _numeric(x):
    return type(x) in (int, float) and -4e6 <= x <= 4e6


def verify_report(spec, result):
    """Check schema, matching frame, limits and consistency. Does not rerun NX."""
    p = validate(spec)
    if (type(result) is not dict or set(result) != {"method", "units", "spec", "rows", "uncertain",
                                                    "max_error_mm", "tolerance_mm"}
            or result["method"] != "uf_trace_bidirectional" or result["units"] != "mm"
            or result["tolerance_mm"] != _TOL or type(result["rows"]) is not list
            or len(result["rows"]) != len(p["offsets"])):
        raise ValueError("invalid section report")
    q = validate(result["spec"])
    if (p["origin"] != q["origin"] or p["offsets"] != q["offsets"]
            or any(abs(x-y) > 1e-12 for name in ("up", "axis")
                   for x, y in zip(p[name], result["spec"][name]))):
        raise ValueError("section frame differs from request")
    count, errors = 0, []
    for offset, row in zip(p["offsets"], result["rows"]):
        if (type(row) is not dict or set(row) != {"offset", "intervals", "uncertain", "reason", "error_mm"}
                or not _numeric(row["offset"]) or row["offset"] != offset
                or type(row["intervals"]) is not list or len(row["intervals"]) > _MAX_HITS//2
                or type(row["uncertain"]) is not bool or type(row["reason"]) is not str):
            raise ValueError("invalid section row")
        if row["uncertain"]:
            if row["intervals"] or row["error_mm"] is not None or row["reason"] not in _REASONS:
                raise ValueError("invalid ambiguous section")
            continue
        if row["reason"] or not _numeric(row["error_mm"]) or not 0 <= row["error_mm"] <= _TOL:
            raise ValueError("invalid section error")
        errors.append(row["error_mm"])
        count += len(row["intervals"])
        end = -math.inf
        for span in row["intervals"]:
            if (type(span) is not list or len(span) != 2 or not all(map(_numeric, span))
                    or span[0]-end <= 2*_TOL or span[1]-span[0] <= 2*_TOL):
                raise ValueError("invalid material interval")
            end = span[1]
    if (count > _MAX_INTERVALS or result["uncertain"] is not (len(errors) < len(p["offsets"]))
            or (errors and not _numeric(result["max_error_mm"]))
            or result["max_error_mm"] != max(errors, default=None)):
        raise ValueError("invalid section summary")
    return True
