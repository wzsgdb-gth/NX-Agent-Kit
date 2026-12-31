"""Compare measured Z-parallel cylindrical faces against a metric flange."""
from decimal import Context, Decimal, localcontext
import math

if __package__:
    from . import flange_spec
else:
    from pathlib import Path
    import sys
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import flange_spec


_TOL = Decimal("0.001")


def _number(value):
    if (type(value) not in (float, int) or not -200000 <= value <= 200000
            or not math.isfinite(value)):
        raise ValueError("invalid cylinder measurement")
    return Decimal(str(value))


def verify(cylinders, params_mm):
    """Return measured rows in OD, bore, then CCW bolt order, starting at +X."""
    centers = flange_spec.expected(params_mm)["hole_centers_mm"]
    targets = [(0, 0, params_mm["od"], 1), (0, 0, params_mm["id"], -1)]
    targets.extend((x, y, params_mm["hole_d"], -1) for x, y in centers)
    if type(cylinders) is not list or len(cylinders) != len(targets):
        raise ValueError("wrong cylinder count")

    # Compare decimal measurements directly so e.g. 80.001 is on the limit.
    ordered = [None] * len(targets)
    with localcontext(Context(prec=50)):
        height = _number(params_mm["h"])
        pitch = _number(params_mm["pcd"])
        expected = [(_number(x), _number(y), _number(d), sign)
                    for x, y, d, sign in targets]
        for row in cylinders:
            if type(row) is not list or len(row) != 6 or type(row[5]) is not int:
                raise ValueError("invalid cylinder row")
            x, y, diameter, lo, hi = map(_number, row[:5])
            if abs(lo) > _TOL or abs(hi - height) > _TOL:
                raise ValueError("wrong cylinder Z limits")
            matches = [i for i, (cx, cy, d, sign) in enumerate(expected)
                       if row[5] == sign and abs(diameter - d) <= _TOL
                       and (x - cx)**2 + (y - cy)**2 <= _TOL**2]
            if len(matches) != 1 or ordered[matches[0]] is not None:
                raise ValueError("missing, ambiguous or duplicate cylinder")
            index = matches[0]
            if index >= 2:
                # Squared diameter avoids rounding a square root at the boundary.
                squared = 4 * (x*x + y*y)
                if not (pitch - _TOL)**2 <= squared <= (pitch + _TOL)**2:
                    raise ValueError("wrong pitch circle diameter")
            ordered[index] = row.copy()
    return ordered
