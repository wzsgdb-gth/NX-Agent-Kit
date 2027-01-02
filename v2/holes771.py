"""Check declared parallel hole groups against expanded cutting operations.

This checks the plan before NX runs, not finished faces or machining tolerances.
Keep a counterbore and its through bore in separate diameter groups.
"""
import math

import operations771


_REQUIRED = {"name", "axis", "indices", "centers", "diameter", "tolerance_mm"}
_EPS = 1e-9  # mm; round-off in rotated patterns


def _check_group(group, steps, resolve, used):
    if type(group) is not dict or set(group) - {"min_web_mm"} != _REQUIRED:
        raise ValueError("expected name, axis, indices, centers, diameter, tolerance_mm and optional min_web_mm")
    name = group["name"]
    if type(name) is not str or not name.strip() or not name.isprintable() or len(name) > 64:
        raise ValueError("expected a 1..64 character name")
    axis = group["axis"]
    if axis not in ("X", "Y", "Z"):
        raise ValueError("invalid hole axis")
    indices, centers = group["indices"], group["centers"]
    if (type(indices) is not list or not 1 <= len(indices) <= len(steps)
            or type(centers) is not list or len(centers) != len(indices)):
        raise ValueError("expected equally many nonempty indices and centers")
    diameter = resolve(group["diameter"])
    tolerance = resolve(group["tolerance_mm"])
    web = resolve(group.get("min_web_mm", 0))
    if diameter <= 0 or tolerance < 0 or web < 0:
        raise ValueError("require positive diameter and nonnegative tolerance and min_web_mm")

    checked = []
    for index, point in zip(indices, centers):
        if type(index) is not int or not 1 <= index <= len(steps):
            raise ValueError("expected an expanded step number from 1 to %d" % len(steps))
        label = "%s, expanded step %d" % (name, index)
        if index in used:
            raise ValueError("%s: repeated hole index" % label)
        op = steps[index - 1]
        if len(op) != 9 or op[1:4] != ("cut", "cyl", axis):
            raise ValueError("%s: expected cylindrical cut along %s" % (label, axis))
        lo, hi, u, v, radius = op[4:]
        if type(point) is not list or len(point) != 2:
            raise ValueError("%s: expected local [u,v]" % label)
        try:
            x, y = (resolve(value) for value in point)
        except ValueError as exc:
            raise ValueError("%s: %s" % (label, exc)) from exc
        distance = math.hypot(u - x, v - y)
        if distance > tolerance + _EPS:
            raise ValueError("%s: center (%g,%g) vs (%g,%g), deviation %.9g mm exceeds %.9g mm"
                             % (label, u, v, x, y, distance, tolerance))
        if abs(2 * radius - diameter) > tolerance + _EPS:
            raise ValueError("%s: diameter %.9g vs %.9g mm, tolerance %.9g mm"
                             % (label, 2 * radius, diameter, tolerance))
        for other, start, end, a, b, r in checked:
            if min(end, hi) - max(start, lo) <= _EPS:
                continue
            clearance = math.hypot(u - a, v - b) - radius - r
            if clearance < web - _EPS:
                reason = "overlap" if clearance < -_EPS else "insufficient web"
                raise ValueError("%s and expanded step %d: %s, clearance %.9g mm below %.9g mm"
                                 % (label, other, reason, clearance, web))
        checked.append((index, lo, hi, u, v, radius))
        used.add(index)


def unchecked_cuts(groups, steps):
    """One-based expanded cylindrical cuts not covered by validated groups.

    A cylindrical cutter can also form an open notch. Never infer a hole or
    generate verification data from the cutting operation itself.
    """
    grouped = {i for group in groups for i in group["indices"]}
    return [i for i, step in enumerate(steps, 1)
            if step[1:3] == ("cut", "cyl") and i not in grouped]


def check_holes(groups, dims, steps):
    """Return number of distinct checked cylindrical cuts, using one-based indices."""
    if type(groups) is not list or len(groups) > 200:
        raise ValueError("expected at most 200 hole groups")
    if not groups:
        return 0
    resolve = operations771._resolver(dims)
    used = set()
    for number, group in enumerate(groups, 1):
        try:
            _check_group(group, steps, resolve, used)
        except ValueError as exc:
            raise ValueError("hole group %d: %s" % (number, exc)) from exc
    return len(used)
