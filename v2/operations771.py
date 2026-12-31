"""Bounded JSON drawing operations to feature_plan primitives (NX Python 3.7).

Profiles use YZ, XZ and XY for X, Y and Z extrusions respectively. A four-item
vertex is [end_u, end_v, via_u, via_v]. Array counts include the seed.
"""
import math
import re

import feature_plan

_COMMON = {"stage", "mode", "shape", "axis", "start", "end"}
_SHAPES = {"box": {"rect"}, "cyl": {"center", "radius"}, "poly": {"points"}}
_AXES = "XYZ"


def _vector(raw, size, resolve):
    if type(raw) is not list or len(raw) != size:
        raise ValueError("expected a vector of length %d" % size)
    return tuple(resolve(item) for item in raw)


def _resolver(dimensions):
    if type(dimensions) is not dict or not 1 <= len(dimensions) <= 128:
        raise ValueError("expected 1..128 dimensions")
    for key, value in dimensions.items():
        if type(key) is not str or key == "pi" or not re.fullmatch("[A-Za-z][A-Za-z0-9_]{0,31}", key):
            raise ValueError("invalid dimension name")
        feature_plan.number(value)
    budget = 16384

    def resolve(value, depth=0):
        nonlocal budget
        budget -= 1
        if budget < 0 or depth > 16:
            raise ValueError("expression budget exceeded")
        if type(value) is str:
            if not value.startswith("$") or value[1:] not in dimensions:
                raise ValueError("unknown dimension reference")
            return dimensions[value[1:]]
        if type(value) is not list:
            return feature_plan.number(value)
        if len(value) != 3 or value[0] not in ("add", "sub", "mul", "div"):
            raise ValueError("expected binary arithmetic expression")
        op, left, right = value
        a, b = resolve(left, depth + 1), resolve(right, depth + 1)
        if op == "add":
            result = a + b
        elif op == "sub":
            result = a - b
        elif op == "mul":
            result = a * b
        elif b == 0:
            raise ValueError("division by zero")
        else:
            result = a / b
        if not -1e12 <= result <= 1e12:
            raise ValueError("arithmetic overflow")
        return result if depth else feature_plan.number(result)

    return resolve


def _axis(name):
    if name not in ("X", "Y", "Z"):
        raise ValueError("axis must be X, Y or Z")
    return _AXES.index(name)


def _seed(step, resolve):
    if type(step) is not dict or type(step.get("shape")) is not str or step["shape"] not in _SHAPES:
        raise ValueError("expected box, cyl or poly")
    shape = step["shape"]
    extra = set(step) & {"repeat", "mirror"}
    if len(extra) > 1 or set(step) != _COMMON | _SHAPES[shape] | extra:
        raise ValueError("invalid operation fields")
    stage, mode, axis = step["stage"], step["mode"], step["axis"]
    _axis(axis)
    if (type(stage) is not str or not 1 <= len(stage) <= 64 or not stage.strip()
            or not stage.isprintable() or mode not in ("add", "cut")):
        raise ValueError("invalid stage or mode")
    start, end = resolve(step["start"]), resolve(step["end"])
    if end - start < .001:
        raise ValueError("start must be below end")
    if shape == "cyl":
        center = _vector(step["center"], 2, resolve)
        return (stage, mode, shape, axis, start, end, *center, resolve(step["radius"]))
    if shape == "box":
        x, y, r, t = _vector(step["rect"], 4, resolve)
        if min(r-x, t-y) < .001:
            raise ValueError("rect requires increasing u and v bounds")
        points = [(x, y), (r, y), (r, t), (x, t)]
    else:
        raw = step["points"]
        if type(raw) is not list or not 3 <= len(raw) <= 150:
            raise ValueError("expected 3..150 vertices")
        points = []
        for p in raw:
            if type(p) is not list or len(p) not in (2, 4) or (not points and len(p) != 2):
                raise ValueError("expected [u,v] or [u,v,via_u,via_v] after the first vertex")
            points.append(_vector(p, len(p), resolve))
    _profile(points)
    return (stage, mode, "poly", axis, start, end, points)


def _cross(a, b, c):
    return (b[0]-a[0])*(c[1]-a[1]) - (b[1]-a[1])*(c[0]-a[0])


def _touches(a, b, c):
    return (abs(_cross(a, b, c)) < 1e-9
            and min(a[0], b[0]) <= c[0] <= max(a[0], b[0])
            and min(a[1], b[1]) <= c[1] <= max(a[1], b[1]))


def _profile(points):
    # Reject crossed/touching straight edges. Arc intersections and boolean
    # feasibility still require the NX kernel.
    if len(set(p[:2] for p in points)) != len(points):
        raise ValueError("repeated vertex; closing edge is implicit")
    edges = []
    for i, b in enumerate(points):
        a = points[i-1][:2]
        if len(b) == 4:
            if abs(_cross(a, b, b[2:])) < 1e-7:
                raise ValueError("collinear arc")
            continue
        for c, d in edges:
            if a == d or b == c:
                if a == d and (_touches(c, d, b) or _touches(a, b, c)):
                    raise ValueError("backtracking edge")
                if b == c and (_touches(c, d, a) or _touches(a, b, d)):
                    raise ValueError("backtracking edge")
                continue
            if ((_cross(a, b, c)*_cross(a, b, d) < 0 and _cross(c, d, a)*_cross(c, d, b) < 0)
                    or _touches(a, b, c) or _touches(a, b, d)
                    or _touches(c, d, a) or _touches(c, d, b)):
                raise ValueError("crossed profile")
        edges.append((a, b))


def _transform(seed, du=0, dv=0, dz=0, su=1, sv=1, sz=1, angle=0):
    # Plane coordinates and extrusion bounds transform independently.
    c, s = math.cos(angle), math.sin(angle)

    def point(x, y):
        if angle:
            x, y = x-du, y-dv
            return (du + c*x - s*y, dv + s*x + c*y)
        return (du + su*x, dv + sv*y)

    lo, hi = sorted((dz + sz*seed[4], dz + sz*seed[5]))
    if seed[2] == "cyl":
        return (*seed[:4], lo, hi, *point(seed[6], seed[7]), seed[8])
    outline = [point(*p[:2]) + (point(*p[2:]) if len(p) == 4 else ()) for p in seed[6]]
    return (*seed[:4], lo, hi, outline)


def _copies(seed, step, resolve):
    depth = _axis(seed[3])
    yield seed
    if "mirror" in step:
        mirror = step["mirror"]
        if type(mirror) is not dict or set(mirror) != {"axis", "at"}:
            raise ValueError("mirror requires axis and at")
        axis = _axis(mirror["axis"])
        offsets = [0, 0, 0]
        signs = [1, 1, 1]
        signs[axis] = -1
        offsets[axis] = 2 * resolve(mirror["at"])
        dz, sz = offsets.pop(depth), signs.pop(depth)
        yield _transform(seed, *offsets, dz, *signs, sz)
    elif "repeat" in step:
        repeat = step["repeat"]
        if (type(repeat) is not dict or set(repeat) not in ({"count", "delta"}, {"count", "center"})
                or type(repeat["count"]) is not int or not 2 <= repeat["count"] <= 32):
            raise ValueError("repeat requires count 2..32 and delta or center")
        count = repeat["count"]
        if "delta" in repeat:
            offset = list(_vector(repeat["delta"], 3, resolve))
            z = offset.pop(depth)
            x, y = offset
            if max(abs(x), abs(y), abs(z)) < .001:
                raise ValueError("pattern step below tolerance")
            for i in range(1, count):
                yield _transform(seed, x*i, y*i, z*i)
        else:
            center = _vector(repeat["center"], 2, resolve)
            for i in range(1, count):
                yield _transform(seed, *center, angle=2*math.pi*i/count)


def _key(op):
    # Ignore starting vertex and winding when detecting coincident copies.
    bounds = tuple(round(t, 8) for t in op[4:6])
    if op[2] == "cyl":
        u, v, r = op[6:]
        if r <= .001 or max(abs(u), abs(v)) + r > 10000:
            raise ValueError("cylinder exceeds bounds")
        return bounds, round(u, 8), round(v, 8)
    points = [tuple(round(t, 8) for t in p) for p in op[6]]
    return bounds, frozenset((frozenset((points[i-1][:2], p[:2])), p[2:])
                              for i, p in enumerate(points))


def compile_steps(steps, dimensions):
    """Return fresh feature tuples, never mutating the source JSON."""
    if type(steps) is not list or not 1 <= len(steps) <= 200:
        raise ValueError("expected 1..200 steps")
    resolve = _resolver(dimensions)
    plan = []
    vertices = 0
    for i, step in enumerate(steps, 1):
        try:
            seed = _seed(step, resolve)
            seen = set()
            for copy in _copies(seed, step, resolve):
                vertices += len(copy[6]) if copy[2] == "poly" else 0
                if len(plan) >= 200 or vertices > 4096:
                    raise ValueError("expanded geometry exceeds budget")
                key = _key(copy)
                if key in seen:
                    raise ValueError("coincident pattern instances")
                seen.add(key)
                plan.append(copy)
        except ValueError as exc:
            raise ValueError("step %d: %s" % (i, exc)) from exc
    feature_plan.validate(plan)
    return plan
