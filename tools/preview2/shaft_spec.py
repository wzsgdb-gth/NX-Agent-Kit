"""Stepped shafts along +X. Metric contract for offline and NX Python 3.7."""
from decimal import Context, Decimal, localcontext
import math


def _length(value, factor):
    if type(value) not in (int, float) or not 0 < value <= 100000:
        raise ValueError("invalid shaft length")
    mm = value * factor
    if not 0.01 <= mm <= 100000:
        raise ValueError("expected 0.01..100000 mm")
    return mm


def normalize(params, units):
    if type(units) is not str or units not in ("mm", "in"):
        raise ValueError("expected mm or in")
    if type(params) is not dict or set(params) != {"segments"}:
        raise ValueError("expected shaft segments only")
    rows = params["segments"]
    if type(rows) is not list or not 2 <= len(rows) <= 8:
        raise ValueError("expected 2..8 shaft segments")
    factor = 25.4 if units == "in" else 1.0
    segments = []
    for row in rows:
        if type(row) is not dict or set(row) != {"d", "l"}:
            raise ValueError("expected d and l")
        d = _length(row["d"], factor)
        length = _length(row["l"], factor)
        # Use decimal millimetres so a shoulder of exactly 0.01 mm is accepted.
        if segments and abs(Decimal(str(d)) - Decimal(str(segments[-1]["d"]))) < Decimal("0.02"):
            raise ValueError("shoulder height below 0.01 mm")
        segments.append({"d": d, "l": length})
    if math.fsum(row["l"] for row in segments) > 100000:
        raise ValueError("shaft longer than 100000 mm")
    return {"segments": segments}


def expected(params):
    rows = normalize(params, "mm")["segments"]
    length = math.fsum(row["l"] for row in rows)
    diameter = max(row["d"] for row in rows)
    radius = diameter / 2
    return {
        "solid_count": 1,
        "bounds_mm": [0.0, -radius, -radius, length, radius, radius],
        "size_mm": [length, diameter, diameter],
        "volume_mm3": math.pi / 4 * math.fsum(row["l"] * row["d"]**2 for row in rows),
    }


def steps(params):
    """Each new cylinder shares the previous end plane. No overlapping stock."""
    result = []
    x = 0.0
    for row in normalize(params, "mm")["segments"]:
        result.append({"op": "unite" if result else "create", "origin_mm": [x, 0.0, 0.0],
                       "diameter_mm": row["d"], "height_mm": row["l"]})
        x += row["l"]
    return result


def verify(rows, params):
    """Check [y,z,diameter,xmin,xmax,orientation] and return actual walls in +X order."""
    segments = normalize(params, "mm")["segments"]
    if type(rows) is not list or len(rows) != len(segments):
        raise ValueError("wrong shaft wall count")
    for row in rows:
        if (type(row) is not list or len(row) != 6 or type(row[5]) is not int or row[5] != 1
                or any(type(n) not in (int, float) or not -200000 <= n <= 200000 for n in row[:5])):
            raise ValueError("invalid external shaft wall")
    ordered = sorted(rows, key=lambda row: row[3])
    with localcontext(Context(prec=50)):
        tol = Decimal("0.001")
        x = Decimal(0)
        for row, spec in zip(ordered, segments):
            y, z, diameter, low, high = (Decimal(str(v)) for v in row[:5])
            end = x + Decimal(str(spec["l"]))
            if (y*y + z*z > tol*tol or abs(diameter - Decimal(str(spec["d"]))) > tol
                    or abs(low - x) > tol or abs(high - end) > tol):
                raise ValueError("shaft measurement mismatch")
            x = end
    return [row.copy() for row in ordered]
