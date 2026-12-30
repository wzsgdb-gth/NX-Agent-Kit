"""Absolute-coordinate checks for the four fixed profile-parts.json fixtures."""
import math

if __package__:
    from .shape_checks import _bounds, _number, _vector
else:
    from shape_checks import _bounds, _number, _vector


_PI = math.pi
_TOL = 0.001 + 1e-12
# Bounds, volume and total exposed area, including all internal walls.
_METRICS = {
    "plate": ((0, 0, 0, 100, 60, 20), 120000-1280*_PI, 18400+512*_PI),
    "extrude": ((0, 0, 0, 80, 40, 15), 36000-375*_PI, 6600+600*math.sqrt(5)+100*_PI),
    "revolve": ((0, -20, -20, 30, 20, 20), 9000*_PI, 2400*_PI),
    "arc_extrude": ((0, 0, 0, 30, 30, 12), 2700*_PI, 720+630*_PI),
}
# Each plane is specified by ax + by + cz = d, independently of normal sense.
_X = (1, 0, 0, 0)
_Y = (0, 1, 0, 0)
_Z = (0, 0, 1, 0)
_PLANES = {
    "plate": [_X, (1, 0, 0, 100), _Y, (0, 1, 0, 60), _Z, (0, 0, 1, 20)],
    "extrude": [(2, -1, 0, 0), (2, 1, 0, 160), _Y, (0, 1, 0, 40), _Z, (0, 0, 1, 15)],
    "revolve": [_X, (1, 0, 0, 30)],
    "arc_extrude": [_X, _Y, _Z, (0, 0, 1, 12)],
}
# Two transverse coordinates and signed radius. A negative radius denotes a bore.
_WALLS = {
    "plate": [(12, 12, -4), (88, 12, -4), (88, 48, -4), (12, 48, -4)],
    "extrude": [(40, 20, -5)],
    "revolve": [(0, 0, 20), (0, 0, -10)],
    "arc_extrude": [(0, 0, 30)],
}


def _parallel(face, normal):
    axis = _vector(face["axis"], 3)
    return min(math.dist(axis, normal), math.dist(axis, [-x for x in normal])) <= 1e-8


def _planes(shape, geometry):
    rows = geometry["plane_data"]
    count = geometry["planes"]
    if type(rows) is not list or type(count) is not int or len(rows) != count:
        raise ValueError("invalid plane data")
    remaining = _PLANES[shape].copy()
    if shape == "revolve" and count == 4:
        remaining *= 2  # Both annular end faces split along the same diameter.
    if len(remaining) != count:
        raise ValueError("wrong plane count")
    for face in rows:
        point = _vector(face["point"], 3)
        for equation in remaining:
            a, b, c, d = equation
            length = math.hypot(a, b, c)
            if (_parallel(face, (a/length, b/length, c/length))
                    and abs(a*point[0]+b*point[1]+c*point[2]-d) <= length*_TOL):
                remaining.remove(equation)
                break
        else:
            raise ValueError("unexpected plane")


def _envelope(boxes, target):
    if len(boxes) == 1:
        _bounds(boxes[0], target)
        return
    if len(boxes) != 2:
        raise ValueError("missing or repeated wall")
    # The two half-turn faces must span the full shaft length, have complementary
    # transverse extents and cover the original circle when taken together.
    a, b = boxes
    for box in boxes:
        _bounds([box[0], 0, 0, box[3], 0, 0], (0, 0, 0, 30, 0, 0))
    if (all(abs(a[i] - b[i]) < _TOL for i in (1, 2, 4, 5))
            or any(abs(a[i] + b[i+3]) > 0.01 or abs(b[i] + a[i+3]) > 0.01
                   for i in (1, 2))):
        raise ValueError("invalid split cylinder")
    _bounds([(min if i < 3 else max)(a[i], b[i]) for i in range(6)], target)


def _walls(shape, geometry):
    rows = geometry["cylinders"]
    groups = {spec: [] for spec in _WALLS[shape]}
    revolve = shape == "revolve"
    if type(rows) is not list or not len(groups) <= len(rows) <= len(groups)*(2 if revolve else 1):
        raise ValueError("wrong cylinder count")
    for face in rows:
        radius = _number(face["radius"])
        sign = face["orientation"]
        if (type(sign) is not int or sign not in (-1, 1) or radius <= 0
                or not _parallel(face, (1, 0, 0) if revolve else (0, 0, 1))):
            raise ValueError("wrong wall sense or direction")
        point = _vector(face["point"], 3)
        center = point[1:] if revolve else point[:2]
        box = _vector(face["bounds"], 6)
        if any(box[i] >= box[i+3] for i in range(3)):
            raise ValueError("invalid wall bounds")
        for spec, boxes in groups.items():
            if abs(2*(radius*sign-spec[2])) <= _TOL and math.dist(center, spec[:2]) <= _TOL:
                boxes.append(box)
                break
        else:
            raise ValueError("incorrect hole or cylinder")
    bounds = _METRICS[shape][0]
    for (x, y, signed), boxes in groups.items():
        r = abs(signed)
        if revolve:
            target = (0, -r, -r, 30, r, r)
        elif shape == "arc_extrude":
            target = bounds
        else:
            target = (x-r, y-r, 0, x+r, y+r, bounds[5])
        if not revolve and len(boxes) != 1:
            raise ValueError("missing or repeated wall")
        _envelope(boxes, target)
    if revolve:
        if geometry["planes"] == 4 and len(rows) != 4:
            raise ValueError("split end planes require split walls")
        # Each split adds two circular edges and two longitudinal seams.
        return 4 + 4*(len(rows)-2) + 2*(geometry["planes"]-2)
    return {"plate": 20, "extrude": 14, "arc_extrude": 9}[shape]


def verify(shape, geometry, body):
    """Validate reopened solid measurements without invoking NX."""
    try:
        bounds, volume, area = _METRICS[shape]
        _bounds(geometry["bounds"], bounds)
        _planes(shape, geometry)
        edges = _walls(shape, geometry)
        if (body["solid"] is not True or type(body["faces"]) is not int
                or body["faces"] != geometry["planes"] + len(geometry["cylinders"])
                or type(body["edges"]) is not int or body["edges"] != edges):
            raise ValueError("unexpected topology")
        for field, target in (("volume_mm3", volume), ("area_mm2", area)):
            if not math.isclose(_number(body[field]), target, rel_tol=1e-6, abs_tol=0.00051):
                raise ValueError("unexpected " + field)
    except (TypeError, KeyError, IndexError, OverflowError):
        raise ValueError("malformed profile fixture") from None
