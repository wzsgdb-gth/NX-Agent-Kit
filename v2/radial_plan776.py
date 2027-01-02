# SPDX-License-Identifier: LicenseRef-NXAK-Personal-1.1
"""Check drawing PCDs and tangent cutting planes in compound plan coordinates.

Angles advance counterclockwise about +Z from +X. The nominal diameter for
flats is twice the centre-to-plane distance. A later operation can remove the
foot of the perpendicular: the evidence here describes tools, not final faces.
"""
import math
import re

import outline776
import section776
import solid_ops


_FIELDS = {"id", "kind", "center", "diameter", "phase_deg", "tolerance_mm", "estimated", "members"}
_EPS = 1e-8


def _dot(a, b):
    return a[0]*b[0]+a[1]*b[1]


def _diff(a, b):
    return (a[0]-b[0], a[1]-b[1])


def _at(c, n, r):
    return [c[0]+n[0]*r, c[1]+n[1]*r]


def _distance(a, b):
    return math.hypot(*_diff(a, b))


def _bore(step, row):
    if step.get("op") != "cylinder":
        raise ValueError("expected a cylinder bore")
    p = {k: v for k, v in step.items() if k not in ("mode", "op")}
    p.setdefault("dir", [0, 0, 1])
    p.setdefault("origin", [0, 0, 0])
    solid_ops.validate(dict(op="solid", kind="cylinder", params=p, snapshot=None))
    x, y, z = solid_ops.vector(p["origin"])
    dx, dy, dz = solid_ops.axis(p["dir"])
    if dx or dy:
        raise ValueError("expected a cylinder parallel to Z")
    row.update(point=[x, y], radius=p["d"]/2, z=sorted([z, z+dz*p["h"]]))


def _flat(step, row):
    if (set(step) != {"op", "mode", "axis", "lo", "hi", "vertices"}
            or step["op"] != "section_prism" or step["axis"] != "Z"):
        raise ValueError("expected a Z section_prism flat")
    section776.volume(step)
    points = step["vertices"]
    edges = [outline776._Edge(tuple(points[i-1][:2]), tuple(end))
             for i, end in enumerate(points)]
    center, normal = row["center"], row["normal"]
    candidates = []
    for edge in edges:
        if edge.arc or abs(_dot(edge.unit, normal)) > _EPS:
            continue
        t = _dot(_diff(center, edge.a), edge.unit)
        if not _EPS < t < edge.length-_EPS:
            continue
        point = _at(edge.a, edge.unit, t)
        if _distance(point, row["nominal"]) <= row["tolerance_mm"] + 1e-10:
            candidates.append((edge, point))
    if len(candidates) != 1:
        raise ValueError("expected one unambiguous straight tangent spanning the design phase")
    line, point = candidates[0]
    n = [-line.unit[1], line.unit[0]]
    if _dot(n, normal) < 0:
        n = [-n[0], -n[1]]
    # The minimum over a circular edge is at an endpoint or its -n extremum.
    for edge in edges:
        if _dot(_diff(edge.a, point), n) < -_EPS:
            raise ValueError("flat tool crosses into the retained side")
        if edge.arc:
            low = _at(edge.c, n, -edge.r)
            if edge.covers(low) and _dot(_diff(low, point), n) < -_EPS:
                raise ValueError("flat arc crosses into the retained side")
    row.update(point=point, z=[step["lo"], step["hi"]])


def compile_groups(steps, groups):
    """Resolve unique one-based tool references; empty groups must be omitted."""
    if type(steps) is not list or not 2 <= len(steps) <= 128:
        raise ValueError("expected 2..128 compound steps")
    if type(groups) is not list or not 1 <= len(groups) <= 16:
        raise ValueError("expected 1..16 radial groups")
    ids, used, rows = set(), set(), []
    for position, group in enumerate(groups, 1):
        if type(group) is not dict or set(group) != _FIELDS:
            raise ValueError("radial group %d: invalid fields" % position)
        name, kind, members = group["id"], group["kind"], group["members"]
        if (type(name) is not str or not re.fullmatch(r"\w[\w.:-]{0,63}", name)
                or name in ids or kind not in ("bore", "flat") or group["estimated"] is not False
                or type(members) is not list or not 2 <= len(members) <= 64):
            raise ValueError("radial group %d: expected unique measured bore or flat group of 2..64" % position)
        ids.add(name)
        if type(group["center"]) is not list or len(group["center"]) != 2:
            raise ValueError("expected radial XY center")
        center = [solid_ops.scalar(v) for v in group["center"]]
        r = solid_ops.scalar(group["diameter"], .001)/2
        phase = solid_ops.scalar(group["phase_deg"])
        tol = solid_ops.scalar(group["tolerance_mm"])
        if not 0 < tol <= .25 or tol+1e-10 >= r*math.sin(math.pi/len(members)):
            raise ValueError("radial group %s: invalid or ambiguous tolerance" % name)
        for i, index in enumerate(members):
            if type(index) is not int or not 1 <= index <= len(steps) or index in used:
                raise ValueError("radial group %s member %d: duplicate or invalid subtract step %r"
                                 % (name, i+1, index if type(index) is int else None))
            used.add(index)
            angle = math.radians(phase+360*i/len(members))
            normal = [math.cos(angle), math.sin(angle)]
            row = dict(id=name, kind=kind, index=index, center=center[:], normal=normal,
                       nominal=_at(center, normal, r), tolerance_mm=tol)
            step = steps[index-1]
            try:
                if type(step) is not dict or step.get("mode") != "subtract":
                    raise ValueError("expected subtract mode")
                (_bore if kind == "bore" else _flat)(step, row)
                error = _distance(row["point"], row["nominal"])
                if error > tol+1e-10:
                    raise ValueError("radial position error %.9g mm exceeds %.9g mm" % (error, tol))
            except (ValueError, TypeError, LookupError, ArithmeticError) as exc:
                raise ValueError("radial group %s step %d: %s" % (name, index, exc)) from exc
            rows.append(row)
    return rows
