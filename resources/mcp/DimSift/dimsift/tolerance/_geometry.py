"""Small-displacement contact rank and finite-sample geometry checks."""

from itertools import combinations
from math import sqrt

from ._values import array, fields, flag, label, number, require


def _point(x):
    return tuple(map(number, array(x, 3, 3)))


def _cross(a, b):
    x, y, z = a
    u, v, w = b
    return y * w - z * v, z * u - x * w, x * v - y * u


def _dot(a, b):
    return sum(x * y for x, y in zip(a, b))


def _rank(rows):
    # Eliminate over rational values. This is exact for the input geometry,
    # without any assumptions about the accuracy of measured point locations.
    basis = {}
    for row in rows:
        for j, pivot in basis.items():
            row = [a - row[j] * b for a, b in zip(row, pivot)]
        j = next((i for i, x in enumerate(row) if x), None)
        if j is not None:
            basis[j] = [x / row[j] for x in row]
    return len(basis)


def datum(data):
    """Count independent point-normal constraints as planar locators are applied."""
    fields(data, "contacts")
    rows, sequence, ids = [], [], set()
    rank = 0
    for c in array(data["contacts"], 1, 8):
        fields(c, "id normal points")
        key = label(c["id"])
        require(key not in ids, "duplicate contact id")
        ids.add(key)
        n = _point(c["normal"])
        require(any(n), "contact normal cannot be zero")
        points = list(map(_point, array(c["points"], 1, 32)))
        require(
            len({_dot(n, p) for p in points}) == 1, "points must lie on the specified nominal plane"
        )
        rows.extend(n + _cross(p, n) for p in points)
        new = _rank(rows)
        sequence.append(dict(id=key, added=new - rank, rank=new))
        rank = new
    return dict(rank=rank, free_dof=6 - rank, dependent_rows=len(rows) - rank, sequence=sequence)


def _flatness_sq(points):
    # For a finite non-collinear point set a narrowest slab is supported by
    # a face or by two nonparallel edges. Compare squared widths exactly.
    edges = [tuple(x - y for x, y in zip(a, b)) for a, b in combinations(points, 2)]
    best = None
    for a, b in combinations(edges, 2):
        n = _cross(a, b)
        if not any(n):
            continue
        heights = [_dot(n, p) for p in points]
        width_sq = (max(heights) - min(heights)) ** 2 / _dot(n, n)
        if not width_sq:
            return width_sq
        if best is None or width_sq < best:
            best = width_sq
    require(best is not None, "collinear points cannot define a plane")
    return best


def _datums(values):
    names = list(map(label, array(values, 1, 3)))
    require(len(names) == len(set(names)), "repeat datum in reference frame")
    return names


def gdt(data):
    """Screen sampled position, planar parallelism or flatness, reporting datum issues separately."""
    require(isinstance(data, dict), "expected a JSON object")
    kind = data.get("kind")
    extra = {
        "position": "datums diameter axis_errors",
        "parallelism": "datums surfaces common",
        "flatness": "points",
    }
    require(isinstance(kind, str) and kind in extra, "unknown control kind")
    fields(data, "kind tolerance " + extra[kind], "" if kind == "flatness" else "expected_datums")
    tol = number(data["tolerance"])
    require(tol > 0, "tolerance must be positive")
    review = []
    details = {}
    if kind != "flatness":
        ds = _datums(data["datums"])
        if "expected_datums" not in data:
            review.append("datum_order_unverified")
        elif ds != _datums(data["expected_datums"]):
            review.append("datum_order_mismatch")
    if kind == "position":
        if not flag(data["diameter"]):
            review.append("diameter_symbol_missing")
        axis = list(map(_point, array(data["axis_errors"], 1, 256)))
        if len({z for x, y, z in axis}) < 2:
            review.append("single_axial_station")
        # The cylindrical zone is fixed by the supplied datum frame. Never
        # re-center the sample and never compare a radius to a diameter.
        size_sq = 4 * max(x * x + y * y for x, y, z in axis)
    elif kind == "parallelism":
        surfaces = [list(map(number, array(s, 3, 256))) for s in array(data["surfaces"], 1, 32)]
        spans = [max(s) - min(s) for s in surfaces]
        joint = max(map(max, surfaces)) - min(map(min, surfaces))
        details.update(individual=spans, combined=joint)
        size_sq = (joint if flag(data["common"]) else max(spans)) ** 2
    else:
        size_sq = _flatness_sq(list(map(_point, array(data["points"], 4, 10))))
    return dict(
        kind=kind,
        sampled_zone=sqrt(size_sq),
        sample_within_zone=size_sq <= tol**2,
        review=review,
        **details,
    )
