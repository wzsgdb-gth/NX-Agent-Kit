"""Independent checks for the three default metric C/F acceptance fixtures."""
import math


_MM = 0.001
# AskBoundingBox can conservatively enclose a face. This allowance only applies
# to outward box padding, never to analytic diameters or cylinder axes.
_PADDING = 0.01
# bounds, planes, edges, volume, surface area
_TARGETS = {
    "serial_box": ((0, 0, 0, 48, 32, 16), 6, 12, 24576, 5632),
    "block": ((0, 0, 0, 40, 30, 20), 6, 12, 24000, 5200),
    "shaft": ((0, -10, -10, 30, 10, 10), 3, 4, 1720*math.pi, 640*math.pi),
    "flange": ((-40, -40, 0, 40, 40, 10), 2, 12, 13110*math.pi, 4042*math.pi),
}
# Axial lower and upper limits, two transverse coordinates, signed radius.
# Negative means an internal face, independently of the axis vector's sign.
_WALLS = {
    "serial_box": (),
    "block": (),
    "shaft": ((0, 10, 0, 0, 10), (10, 30, 0, 0, 6)),
    "flange": ((0, 10, 0, 0, 40), (0, 10, 0, 0, -15),
               (0, 10, 30, 0, -4), (0, 10, 0, 30, -4),
               (0, 10, -30, 0, -4), (0, 10, 0, -30, -4)),
}


# E starts with a tube, followed by four cuts in the acceptance plan order.
# Each cut removes two circular patches and adds the inner cylinder wall.
for _n in range(4):
    _key = "ring_" + str(_n)
    _TARGETS[_key] = (_TARGETS["flange"][0], 2, 4 + 2*_n,
                      (13750 - 160*_n)*math.pi, (3850 + 48*_n)*math.pi)
    _WALLS[_key] = _WALLS["flange"][:2+_n]


def _number(value):
    if type(value) not in (int, float) or not math.isfinite(value):
        raise ValueError("invalid measurement")
    return value


def _vector(values, size):
    if type(values) is not list or len(values) != size:
        raise ValueError("invalid vector")
    return [_number(v) for v in values]


def _bounds(values, expected):
    for i, value in enumerate(_vector(values, 6)):
        outward = (value - expected[i]) * (-1 if i < 3 else 1)
        if not -_MM - 1e-12 <= outward <= _PADDING + 1e-12:
            raise ValueError("unexpected bounding box")


def _wall(face, axis, remaining):
    direction = _vector(face["axis"], 3)
    point = _vector(face["point"], 3)
    radius = _number(face["radius"])
    sense = face["orientation"]
    if type(sense) is not int or sense not in (-1, 1) or radius <= 0:
        raise ValueError("invalid cylinder")
    transverse = [i for i in range(3) if i != axis]
    if (abs(abs(direction[axis]) - 1) > 1e-8
            or math.hypot(*(direction[i] for i in transverse)) > 1e-8):
        raise ValueError("unexpected axis direction")
    center = [point[i] for i in transverse]
    for spec in remaining:
        low, high, x, y, signed = spec
        if (abs(2 * (radius * sense - signed)) > _MM + 1e-12
                or math.hypot(center[0] - x, center[1] - y) > _MM + 1e-12):
            continue
        if (x or y) and abs(2 * math.hypot(*center) - 60) > _MM + 1e-12:
            raise ValueError("unexpected pitch diameter")
        minimum = [x - abs(signed), y - abs(signed)]
        maximum = [x + abs(signed), y + abs(signed)]
        minimum.insert(axis, low)
        maximum.insert(axis, high)
        _bounds(face["bounds"], minimum + maximum)
        remaining.remove(spec)
        return
    raise ValueError("unexpected or repeated cylindrical wall")


def verify(shape, geometry, body):
    """Check one reopened solid. No NX calls or request-side geometry helpers."""
    try:
        bounds, planes, edges, volume, area = _TARGETS[shape]
        remaining = list(_WALLS[shape])
        if body["solid"] is not True:
            raise ValueError("expected solid")
        for actual, expected in ((geometry["planes"], planes), (body["edges"], edges),
                                 (body["faces"], planes + len(remaining))):
            if type(actual) is not int or actual != expected:
                raise ValueError("unexpected topology")
        for field, target in (("volume_mm3", volume), ("area_mm2", area)):
            # solid_probe rounds both values to three decimals.
            if not math.isclose(_number(body[field]), target, rel_tol=1e-6, abs_tol=0.00051):
                raise ValueError("unexpected " + field)
        _bounds(geometry["bounds"], bounds)
        walls = geometry["cylinders"]
        if type(walls) is not list or len(walls) != len(remaining):
            raise ValueError("unexpected cylinder count")
        for face in walls:
            _wall(face, 0 if shape == "shaft" else 2, remaining)
    except (KeyError, TypeError, OverflowError, IndexError):
        raise ValueError("malformed acceptance fixture") from None
