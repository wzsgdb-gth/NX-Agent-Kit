"""Fixed through-hole flange contract. No NX, file system or transport imports."""
import math


_LENGTHS = ("od", "id", "h", "pcd", "hole_d")


def normalize(params, units):
    """Validate exactly one flange and return a fresh metric parameter dictionary."""
    if type(units) is not str or units not in ("mm", "in"):
        raise ValueError("flange units must be mm or in")
    if not isinstance(params, dict) or set(params) != set(_LENGTHS) | {"count"}:
        raise ValueError("expected od, id, h, pcd, hole_d and count")
    count = params["count"]
    if type(count) is not int or not 2 <= count <= 32:
        raise ValueError("expected 2..32 holes")
    scale = 25.4 if units == "in" else 1.0
    mm = {}
    for name in _LENGTHS:
        raw = params[name]
        # Bound before converting to avoid OverflowError on arbitrary-size integers.
        if type(raw) not in (float, int) or not 0 < raw <= 100000:
            raise ValueError("invalid length: " + name)
        value = raw * scale
        if not 0.01 <= value <= 100000:
            raise ValueError("expected 0.01..100000 mm: " + name)
        mm[name] = value
    mm["count"] = count
    pitch, d = mm["pcd"], mm["hole_d"]
    if min((pitch - d - mm["id"]) / 2,
           (mm["od"] - pitch - d) / 2,
           pitch * math.sin(math.pi / count) - d) < 0.01:
        raise ValueError("insufficient spacing or edge clearance")
    if mm["h"] + 2 > 100000:
        raise ValueError("through-cut depth exceeds 100000 mm")
    return mm


def expected(params_mm):
    """Absolute axes, lower face at Z=0, holes counterclockwise from +X."""
    p = normalize(params_mm, "mm")
    od, bore, h, pitch, d = (p[name] for name in _LENGTHS)
    count = p["count"]
    radius = od / 2
    ring = pitch / 2
    centers = []
    for index in range(count):
        quadrant, remainder = divmod(4 * index, count)
        if not remainder:
            # Exact axes also avoid spurious tiny offsets in serialized plans.
            centers.append([[ring, 0.0], [0.0, ring], [-ring, 0.0], [0.0, -ring]][quadrant])
        else:
            angle = 2 * math.pi * index / count
            centers.append([ring * math.cos(angle), ring * math.sin(angle)])
    return {
        "solid_count": 1,
        "size_mm": [od, od, h],
        "bounds_mm": [-radius, -radius, 0.0, radius, radius, h],
        "volume_mm3": math.pi / 4 * h * ((od - bore) * (od + bore) - count * d * d),
        "hole_centers_mm": centers,
    }
