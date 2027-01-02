# SPDX-License-Identifier: LicenseRef-NXAK-Personal-1.1
"""Conservative preflight for sewing four-sided normalized rational sheets.

One connected, orientable shell only. Edges must correspond over their whole
domain in the same or reversed normalized parameter, with a unique pair per
endpoint pair. This excludes partial joins, T-joints and coincident vertices
with ambiguous adjacency. Preflight cannot establish absence of intersections,
sheet validity or the requested volume. Verify the actual sewn solid in NX.
"""
from decimal import Decimal
from math import cos, factorial, fsum, pi

import continuity776 as geom
import surface776 as surface
from trim776 import _clip


def _reverse(knots):
    return [float(Decimal(1)-Decimal(str(x))) for x in reversed(knots)]


def _flip(p):
    return surface.validate(dict(p, poles=[row[::-1] for row in p["poles"]],
                                 weights=[row[::-1] for row in p["weights"]],
                                 knots_u=_reverse(p["knots_u"])))


def _boundaries(p):
    # Positive boundary traversal for the local U x V normal.
    net = [[(x*w, y*w, z*w, w) for (x, y, z), w in zip(row, weights)]
           for row, weights in zip(p["poles"], p["weights"])]
    return [(net[0], p["knots_u"], p["degree_u"]),
            ([row[-1] for row in net], p["knots_v"], p["degree_v"]),
            (net[-1][::-1], _reverse(p["knots_u"]), p["degree_u"]),
            ([row[0] for row in reversed(net)], _reverse(p["knots_v"]), p["degree_v"])]


def _binomial(n, k):
    return factorial(n)//factorial(k)//factorial(n-k)


def _bounded_difference(a, b, tolerance):
    # For homogeneous Beziers X/W and Y/V the difference has controls
    # derived from (XV-YW)/(WV). Its positive weights bound the entire
    # curve by the convex hull, even if degrees and rational weights differ.
    m, n = len(a)-1, len(b)-1
    for k in range(m+n+1):
        terms = [(_binomial(m, i)*_binomial(n, k-i), a[i], b[k-i])
                 for i in range(max(0, k-n), min(k, m)+1)]
        denominator = fsum(c*x[3]*y[3] for c, x, y in terms)
        numerator = [fsum(c*(x[d]*y[3]-x[3]*y[d]) for c, x, y in terms) for d in range(3)]
        if denominator <= 0 or geom._norm(numerator) > tolerance*denominator:
            raise ValueError("unconfirmed full edge within sewing tolerance")


def _match(first, second, same, tolerance):
    a, ka, m = first
    b, kb, n = second
    if not same:
        b, kb = b[::-1], _reverse(kb)
    # Split at every break from either side. Reject numerically ambiguous
    # refinements rather than silently coalescing distinct breakpoints.
    knots = sorted(set(ka+kb))
    for lo, hi in zip(knots, knots[1:]):
        if hi-lo < 1.e-12:
            raise ValueError("ambiguous common edge knots")
        x, _ = _clip(a, ka, m, [lo, hi])
        y, _ = _clip(b, kb, n, [lo, hi])
        if len(x) != m+1 or len(y) != n+1:
            raise ValueError("failed edge refinement")
        _bounded_difference(x, y, tolerance)


def _vertex(groups, point, tolerance):
    matches = []
    for i, group in enumerate(groups):
        near = [surface._distance(point, q) <= tolerance for q in group]
        if any(near):
            if not all(near):
                raise ValueError("ambiguous corner tolerance")
            matches.append(i)
    if not matches:
        groups.append([point])
        return len(groups)-1
    if len(matches) != 1:
        raise ValueError("ambiguous corner match")
    groups[matches[0]].append(point)
    return matches[0]


def _walk(graph):
    # Across an edge, adjacent boundaries must travel in opposite directions.
    seed = next(iter(graph))
    flips, todo = {seed: False}, [seed]
    while todo:
        i = todo.pop()
        for j, same in graph[i]:
            required = flips[i] != same
            if j not in flips:
                flips[j] = required
                todo.append(j)
            elif flips[j] != required:
                raise ValueError("non-orientable shell")
    if len(flips) != len(graph):
        raise ValueError("disconnected shell or split vertex fan")
    return flips


def _orient(sheets, tolerance, pairs=None):
    groups, edges = [], {}
    graph = {i: [] for i in range(len(sheets))}
    for i, p in enumerate(sheets):
        grid = p["poles"]
        vertices = [_vertex(groups, x, tolerance)
                    for x in (grid[0][0], grid[0][-1], grid[-1][-1], grid[-1][0])]
        if len(set(vertices)) != 4:
            raise ValueError("collapsed sheet corners")
        for j, curve in enumerate(_boundaries(p)):
            start, end = vertices[j], vertices[(j+1)%4]
            edges.setdefault(tuple(sorted((start, end))), []).append((i, start, curve, j))
    fans = [{} for _ in groups]
    for endpoints, pair in edges.items():
        if len(pair) != 2:
            raise ValueError("expected one mate per full edge")
        (a, u, first, ia), (b, v, second, ib) = pair
        _match(first, second, u == v, tolerance)
        if pairs is not None:
            # _boundaries traverses sides 2 and 3 against increasing UV.
            names = ("v0", "u1", "v1", "u0")
            reverse = (u != v) ^ (ia >= 2) ^ (ib >= 2)
            pairs.append((a, names[ia], b, names[ib], reverse))
        graph[a].append((b, u == v))
        graph[b].append((a, u == v))
        for key in endpoints:
            fans[key].setdefault(a, []).append((b, False))
            fans[key].setdefault(b, []).append((a, False))
    flips = _walk(graph)
    for fan in fans:
        _walk(fan)
    return [_flip(p) if flips[i] else p for i, p in enumerate(sheets)]


def _screen(sheets):
    # Coarse degeneracy screen, not a volume measurement or intersection test.
    base = sheets[0]["poles"][0][0]
    contributions = []
    for p in sheets:
        grid = []
        for v in (0., .5, 1.):
            row = []
            for u in (0., .5, 1.):
                j = geom._jet(p, u, v, False, False)
                a, b = j["du"], j["dv"]
                if geom._norm(geom._cross(a, b)) <= max(1.e-12, 1.e-8*geom._norm(a)*geom._norm(b)):
                    raise ValueError("singular sheet sample")
                row.append(geom._sub(j["point"], base))
            grid.append(row)
        for lower, upper in zip(grid, grid[1:]):
            for a, b, c, d in zip(lower, lower[1:], upper[1:], upper):
                contributions.extend((geom._dot(a, geom._cross(b, c)), geom._dot(a, geom._cross(c, d))))
    if abs(fsum(contributions)) < 6.e-9:
        raise ValueError("collapsed sampled enclosure")


def validate(spec):
    """Normalize parameters only. No NX execution or solid acceptance."""
    if type(spec) is not dict or set(spec) != {"sheets", "tolerance_mm", "expected_mm3"}:
        raise ValueError("expected sheets, tolerance_mm and expected_mm3")
    tolerance = surface._value(spec["tolerance_mm"], .0001, .01)
    expected = surface._value(spec["expected_mm3"], 1.e-9, 1.e17)
    sheets = _shell(spec["sheets"], tolerance)
    return dict(sheets=sheets, tolerance_mm=tolerance, expected_mm3=expected)


def _shell(items, tolerance, pairs=None):
    if type(items) is not list or not 4 <= len(items) <= 32:
        raise ValueError("expected 4..32 sheets")
    tolerance = surface._value(tolerance, .0001, .01)
    parsed = [surface.validate(p) for p in items]
    if sum(len(row) for p in parsed for row in p["poles"]) > 1728:
        raise ValueError("expected at most 1728 poles in total")
    sheets = _orient(parsed, tolerance, pairs)
    # Recheck the actual reversed knot vectors as floating-point data.
    # Never return a normalization that would fail or drift on revalidation.
    if sheets != parsed and _orient(sheets, tolerance) != sheets:
        raise ValueError("unstable shell orientation")
    _screen(sheets)
    return sheets


# Work is bounded independently from the number of poles. Dense knot grids
# can otherwise consume a large amount of time even at low polynomial degree.
_ORDERS = (10, 16)
_MAX_EVALUATIONS = 200000


def _gauss(n):
    """Positive-weight Gauss-Legendre rule on (-1, 1), even n only."""
    nodes = []
    for i in range(n//2):
        x = cos(pi*(i+.75)/(n+.5))
        for _ in range(20):
            a, b = 1., x
            for k in range(2, n+1):
                a, b = b, ((2*k-1)*x*b-(k-1)*a)/k
            slope = n*(a-x*b)/(1-x*x)
            delta = b/slope
            if abs(delta) < 1.e-15:
                break
            x -= delta
        else:
            raise ValueError("quadrature root did not converge")
        weight = 2/((1-x*x)*slope*slope)
        nodes.extend(((-x, weight), (x, weight)))
    return sorted(nodes)


def _spans(knots):
    return [(a, b) for a, b in zip(knots, knots[1:]) if a < b]


def _stations(p, axis, spans, rule):
    # Cache basis values and analytic first derivatives by univariate station.
    knots, degree = p["knots_"+axis], p["degree_"+axis]
    for a, b in spans:
        stations = []
        for node, weight in rule:
            basis = geom._basis(knots, degree, a+(node+1)*(b-a)/2, False)
            active = [(i, value, deriv) for i, (value, deriv, _) in enumerate(basis)
                      if value or deriv]
            stations.append((weight*(b-a)/2, active))
        yield stations


def _project(data, basis, derivative):
    return tuple(fsum(data[term[0]][d]*term[derivative] for term in basis)
                 for d in range(4))


def _flux(h, hu, hv):
    # For a homogeneous numerator H=(X,Y,Z,W), S=H.xyz/W. Differentiate
    # the quotient explicitly. Translation was applied before weighting.
    w = h[3]
    if not w > 0:
        raise ValueError("singular homogeneous surface")
    point = [x/w for x in h[:3]]
    du = [(hu[k]-hu[3]*point[k])/w for k in range(3)]
    dv = [(hv[k]-hv[3]*point[k])/w for k in range(3)]
    return geom._dot(point, geom._cross(du, dv))/3


def _integrals(p, net, spans_u, spans_v, rule):
    vs = list(_stations(p, "v", spans_v, rule))
    for us in _stations(p, "u", spans_u, rule):
        # Contract in U once per station, then reuse for all V spans.
        columns = [(wu, [_project(row, u, 1) for row in net],
                    [_project(row, u, 2) for row in net]) for wu, u in us]
        for stations in vs:
            yield fsum(wu*wv*_flux(_project(h, v, 1), _project(hu, v, 1), _project(h, v, 2))
                       for wu, h, hu in columns for wv, v in stations)


def estimate_volume(sheets, tolerance_mm):
    """Estimate positive design volume in mm^3 via divergence of S/3.

    Compares two quadrature orders on each knot cell. Order agreement is
    neither an error bound nor proof of no self-intersections. It does not
    account for NX sewing adjustments or replace an independent measurement.
    """
    patches = _shell(sheets, tolerance_mm)
    cells = [(p, _spans(p["knots_u"]), _spans(p["knots_v"])) for p in patches]
    if sum(len(u)*len(v) for _, u, v in cells)*sum(n*n for n in _ORDERS) > _MAX_EVALUATIONS:
        raise ValueError("volume integration work limit exceeded")
    points = [pt for p in patches for row in p["poles"] for pt in row]
    base = [(min(axis)+max(axis))/2 for axis in zip(*points)]
    rules = [_gauss(n) for n in _ORDERS]
    terms, differences = [], []
    for p, u, v in cells:
        net = [[tuple((x-y)*w for x, y in zip(pt, base))+(w,)
                for pt, w in zip(row, weights)]
               for row, weights in zip(p["poles"], p["weights"])]
        low, high = (_integrals(p, net, u, v, rule) for rule in rules)
        for a, b in zip(low, high):
            terms.append(b)
            differences.append(abs(b-a))
    volume = abs(fsum(terms))
    if not 1.e-9 <= volume <= 1.e17:
        raise ValueError("invalid estimated volume")
    if fsum(differences) > 1.e-8*volume or fsum(map(abs, terms)) > 1.e6*volume:
        raise ValueError("volume integration did not converge or is ill-conditioned")
    return volume


_SEAM_BUDGET = 8192


def seam_report(sheets, tolerance_mm):
    """Sample every paired edge in original one-based sheet coordinates.

    Include both endpoints of every nonempty common knot span. The maximum
    includes jumps across internal knots, identified by source a_knot/b_knot.
    A sharp edge is not a sewing failure. This is neither a proof of global
    smoothness nor a measurement of the persisted NX solid.
    """
    pairs = []
    _shell(sheets, tolerance_mm, pairs)
    source = [surface.validate(s) for s in sheets]
    # Count the union conservatively before continuity.check merges roundoff.
    spans = 0
    for a, ea, b, eb, reverse in pairs:
        ka, kb = geom._knots(source[a], ea), geom._knots(source[b], eb)
        spans += len(set(ka) | {1-x if reverse else x for x in kb})-1
    n = min(64, _SEAM_BUDGET//spans-1)
    if n < 2:
        raise ValueError("seam sampling work limit exceeded")
    result = dict(scope="planned_seam_samples", sampled_only=True, complete=True,
                  edges=len(pairs), samples=0, samples_per_span=n, unresolved=0,
                  unresolved_seams=[], max_angle_deg=None, max_gap_mm=None,
                  worst_seam=None, worst_gap_seam=None)
    for a, ea, b, eb, reverse in pairs:
        check = geom.check(source[a], ea, source[b], eb, reverse=reverse,
                           samples_per_span=n, gap_mm=tolerance_mm)
        key = dict(sheet_a=a+1, edge_a=ea, sheet_b=b+1, edge_b=eb, reverse=reverse)
        result["samples"] += check["samples"]
        if check["singular_samples"]:
            result["complete"] = False
            result["unresolved"] += 1
            if len(result["unresolved_seams"]) < 4:
                first = check["singular_samples"][0]
                result["unresolved_seams"].append(dict(key, t=first["t"], side=first["side"],
                                                       count=len(check["singular_samples"])))
        for metric, field, location in (("normal_deg", "max_angle_deg", "worst_seam"),
                                        ("gap_mm", "max_gap_mm", "worst_gap_seam")):
            reading = check["worst"].get(metric)
            if reading and (result[field] is None or reading["value"] > result[field]):
                result[field] = reading["value"]
                result[location] = dict(key, t=reading["t"], side=reading["side"],
                                        source=reading["source"])
    return result
