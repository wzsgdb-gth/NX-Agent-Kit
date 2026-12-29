"""Worst-case bounds and small constrained counterexamples in millimetres."""

from fractions import Fraction
from itertools import combinations
from math import comb

from ._values import array, band, fields, mapping, number, require


def fit(data):
    """Compute diametral clearance from hole and shaft limits, then a radial budget."""
    fields(data, "hole shaft position_diameter radial_error required_radial")
    hole, shaft = map(band, (data["hole"], data["shaft"]))
    require(min(hole[0], shaft[0]) > 0, "diameters must be positive")
    position = number(data["position_diameter"], minimum=0)
    error = number(data["radial_error"], minimum=0)
    required = number(data["required_radial"], minimum=0)
    lo, hi = hole[0] - shaft[1], hole[1] - shaft[0]
    kind = (
        "line_to_line"
        if lo == hi == 0
        else "clearance" if lo >= 0 else "interference" if hi <= 0 else "transition"
    )
    net = (lo - position) / 2 - error
    return dict(
        fit=kind,
        diametral_clearance=[lo, hi],
        minimum_net_radial=net,
        radial_margin=net - required,
        within_budget=net >= required,
    )


def _expression(data, names, *, cover=False):
    terms = mapping(data["terms"], number)
    require(terms.keys() <= names, "term refers to an unknown variable")
    require(all(terms.values()), "omit terms with zero coefficient")
    if cover:
        require(terms.keys() == names, "unused variables in expression")
    return terms, number(data.get("offset", 0))


def _summary(limits, lo, hi, low_case, high_case):
    result = dict(
        minimum=lo,
        maximum=hi,
        midpoint=(lo + hi) / 2,
        minimum_case=low_case,
        maximum_case=high_case,
    )
    if limits is not None:
        result.update(
            lower_margin=lo - limits[0],
            upper_margin=limits[1] - hi,
            within_limits=limits[0] <= lo and hi <= limits[1],
        )
    return result


def _range(variables, terms, offset, limits):
    low, high = {}, {}
    for key, k in terms.items():
        a, b = variables[key]
        low[key], high[key] = (a, b) if k > 0 else (b, a)
    lo = offset + sum(k * low[key] for key, k in terms.items())
    hi = offset + sum(k * high[key] for key, k in terms.items())
    return _summary(limits, lo, hi, low, high)


def stack(data):
    """Bound a signed linear stack with independent intervals and return both corners."""
    fields(data, "variables terms", "offset limits")
    variables = mapping(data["variables"], band)
    terms, offset = _expression(data, variables.keys(), cover=True)
    limits = band(data["limits"]) if "limits" in data else None
    result = _range(variables, terms, offset, limits)
    result["width_contributions"] = {
        key: abs(k) * (variables[key][1] - variables[key][0]) for key, k in terms.items()
    }
    return result


def allocate(data):
    """Allocate symmetric tolerances by weights with fixed contributors held unchanged."""
    fields(data, "variables terms limits weights", "offset")
    variables = mapping(data["variables"], band)
    terms, offset = _expression(data, variables.keys(), cover=True)
    limits = band(data["limits"])
    weights = mapping(data["weights"], number)
    require(
        weights.keys() <= variables.keys() and all(w > 0 for w in weights.values()),
        "weights must be positive and refer to existing variables",
    )
    centers = {key: sum(variables[key]) / 2 for key in weights}
    fixed = variables | {key: (c, c) for key, c in centers.items()}
    base = _range(fixed, terms, offset, limits)
    available = min(base["lower_margin"], base["upper_margin"])
    if available < 0:
        return dict(feasible=False, available=available, fixed_case=base)
    total = sum(weights.values())
    radii = {key: available * w / (total * abs(terms[key])) for key, w in weights.items()}
    choices = variables | {k: (centers[k] - t, centers[k] + t) for k, t in radii.items()}
    return dict(
        feasible=True,
        available=available,
        half_widths=radii,
        proposed=choices,
        verified_stack=_range(choices, terms, offset, limits),
    )


def _intersection(planes):
    """Solve a square system. Parallel or dependent boundary rows give no vertex."""
    table = [list(row) + [rhs] for row, rhs in planes]
    for j in range(len(table)):
        pivot = next((i for i in range(j, len(table)) if table[i][j]), None)
        if pivot is None:
            return None
        table[j], table[pivot] = table[pivot], table[j]
        table[j] = [x / table[j][j] for x in table[j]]
        for i, row in enumerate(table):
            if i != j and row[j]:
                table[i] = [x - row[j] * y for x, y in zip(row, table[j])]
    return tuple(row[-1] for row in table)


def _dot(a, b):
    return sum(x * y for x, y in zip(a, b))


def witness(data):
    """Find extremes of a bounded linear stack subject to coupled linear bands."""
    fields(data, "variables terms limits constraints", "offset")
    variables = mapping(data["variables"], band, maximum=5)
    names = variables.keys()
    terms, offset = _expression(data, names)
    target = band(data["limits"])
    objective = [terms.get(k, Fraction(0)) for k in names]
    used = set(terms)
    bands = [([Fraction(i == name) for i in names], bounds) for name, bounds in variables.items()]
    for item in array(data["constraints"], 0, 12):
        fields(item, "terms limits", "offset")
        coefficients, shift = _expression(item, names)
        used.update(coefficients)
        lo, hi = band(item["limits"])
        bands.append(([coefficients.get(k, Fraction(0)) for k in names], (lo - shift, hi - shift)))
    require(used == names, "unused variables in model")
    planes = [(row, v) for row, bounds in bands for v in sorted(set(bounds))]
    count = comb(len(planes), len(variables))
    require(count <= 5000, "too many intersections, reduce variables or constraints")

    # A bounded nonempty polytope attains both extrema at vertices, even for
    # lower-dimensional feasible regions. Include equalities only once above.
    vertices = set()
    for active in combinations(planes, len(variables)):
        point = _intersection(active)
        if point is not None and all(a <= _dot(row, point) <= b for row, (a, b) in bands):
            vertices.add(point)
    if not vertices:
        return dict(feasible=False, vertices=0)
    scores = [(offset + _dot(objective, point), point) for point in vertices]
    lo, a = min(scores)
    hi, b = max(scores)
    result = _summary(target, lo, hi, dict(zip(names, a)), dict(zip(names, b)))
    result.update(
        feasible=True,
        vertices=len(vertices),
        minimum_case_exact=dict(zip(names, map(str, a))),
        maximum_case_exact=dict(zip(names, map(str, b))),
    )
    return result
