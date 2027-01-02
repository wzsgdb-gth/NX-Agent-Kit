# SPDX-License-Identifier: LicenseRef-NXAK-Personal-1.1
"""Sampled seam continuity of two surface776 control nets.

Normalized edge parameters must correspond directly or in reverse. This is
not a closest-point comparison, a kernel inspection, or a bound between
samples. Differential quantities use analytic homogeneous derivatives.
"""
import math

import surface776


def _mul(k, v):
    return [k*x for x in v]


def _sub(a, b):
    return [x-y for x, y in zip(a, b)]


def _dot(a, b):
    return math.fsum(x*y for x, y in zip(a, b))


def _cross(a, b):
    return [a[1]*b[2]-a[2]*b[1], a[2]*b[0]-a[0]*b[2], a[0]*b[1]-a[1]*b[0]]


def _norm(v):
    return math.sqrt(_dot(v, v))


def _angle(a, b):
    return math.degrees(math.atan2(_norm(_cross(a, b)), _dot(a, b)))


def _basis(knots, d, t, left):
    # Choose exactly one nonempty span even at knots of full multiplicity.
    left = t == 1. or (left and t != 0.)
    row = [(float(a < t <= b if left else a <= t < b), 0., 0.)
           for a, b in zip(knots, knots[1:])]
    for order in range(1, d+1):
        nxt = []
        for i in range(len(row)-1):
            h = knots[i+order]-knots[i]
            k = knots[i+order+1]-knots[i+1]
            a = (t-knots[i])/h if h else 0.
            b = (knots[i+order+1]-t)/k if k else 0.
            x, y = row[i], row[i+1]
            nxt.append((a*x[0]+b*y[0],
                        order*((x[0]/h if h else 0.)-(y[0]/k if k else 0.)),
                        order*((x[1]/h if h else 0.)-(y[1]/k if k else 0.))))
        row = nxt
    return row


def _jet(p, u, v, left_u, left_v):
    bu = _basis(p["knots_u"], p["degree_u"], u, left_u)
    bv = _basis(p["knots_v"], p["degree_v"], v, left_v)
    terms = [(x, y, p["weights"][j][i], p["poles"][j][i])
             for j, y in enumerate(bv) if any(y) for i, x in enumerate(bu) if any(x)]

    def homogeneous(r, s):
        coeffs = [(x[r]*y[s]*w, pt) for x, y, w, pt in terms]
        return ([math.fsum(c*pt[k] for c, pt in coeffs) for k in range(3)],
                math.fsum(c for c, pt in coeffs))

    h, w = homogeneous(0, 0)
    if w <= 0:
        raise ValueError("singular rational basis")
    point = _mul(1/w, h)

    def partial(r, s):
        raw, weight = homogeneous(r, s)
        return _mul(1/w, _sub(raw, _mul(weight, point))), weight

    du, wu = partial(1, 0)
    dv, wv = partial(0, 1)
    duu = _sub(partial(2, 0)[0], _mul(2*wu/w, du))
    dvv = _sub(partial(0, 2)[0], _mul(2*wv/w, dv))
    duv = _sub(_sub(partial(1, 1)[0], _mul(wu/w, dv)), _mul(wv/w, du))
    return dict(point=point, du=du, dv=dv, duu=duu, duv=duv, dvv=dvv)


def derivatives(spec, u, v, left_u=False, left_v=False):
    """Point and partial derivatives up to order two in normalized UV."""
    if type(left_u) is not bool or type(left_v) is not bool:
        raise ValueError("expected boolean knot side flags")
    return _jet(surface776.validate(spec), surface776._value(u, 0., 1.),
                surface776._value(v, 0., 1.), left_u, left_v)


def _frame(jet, edge, reverse, second):
    # A seam frame has unit tangent along increasing common parameter
    # and co-normal into patch A, out of patch B. Equal tangent planes
    # with both patches on the same side must not pass as a smooth join.
    fixed = edge[0]
    varying = "v" if fixed == "u" else "u"
    sign = -1 if reverse else 1
    cross_sign = (1 if edge[1] == "0" else -1)*(-1 if second else 1)
    a = _mul(sign, jet["d"+varying])
    b = _mul(cross_sign, jet["d"+fixed])
    speed, transverse = _norm(a), _norm(b)
    if min(speed, transverse) < 1.e-9:
        return None
    tangent = _mul(1/speed, a)
    normal = _cross(tangent, b)
    height = _norm(normal)
    if height < max(1.e-9, transverse*1.e-7):
        return None
    normal = _mul(1/height, normal)
    # Convert the second fundamental form to the orthonormal seam frame.
    # This retains mixed curvature and ignores tangential changes in speed.
    aa = _dot(normal, jet["d"+varying*2])
    ab = sign*cross_sign*_dot(normal, jet["duv"])
    bb = _dot(normal, jet["d"+fixed*2])
    q = _dot(b, tangent)/speed
    shape = [aa/speed**2, (ab-q*aa)/(speed*height),
             (bb-2*q*ab+q*q*aa)/height**2]
    return tangent, normal, shape


def _knots(p, edge):
    if type(edge) is not str or edge not in ("u0", "u1", "v0", "v1"):
        raise ValueError("edge must be u0, u1, v0 or v1")
    return p["knots_v" if edge[0] == "u" else "knots_u"]


def _sample(p, edge, t, left, reverse, second):
    x = 1-t if reverse else t
    # Restore exact one-sided selection after a floating-point 1-(1-k).
    nearest = min(_knots(p, edge), key=lambda k: abs(k-x))
    if abs(x-nearest) <= 1.e-14:
        x = nearest
    uv = [float(edge[1]), x] if edge[0] == "u" else [x, float(edge[1])]
    jet = _jet(p, *uv, left != reverse, left != reverse)
    return dict(point_mm=jet["point"], uv=uv), _frame(jet, edge, reverse, second)


def _curvature(a, b):
    # Spectral norm of the symmetric difference, i.e. largest absolute
    # discrepancy of normal curvature over all unit tangent directions.
    x, y, z = _sub(a, b)
    return abs((x+z)/2)+math.hypot((x-z)/2, y)


def check(a, edge_a, b, edge_b, reverse=False, samples_per_span=8,
          gap_mm=.001, angle_deg=.1, curvature_per_mm=.0001):
    """Compare two full boundary curves at common normalized parameters.

    At internal knots test both limits and check for a crease in either
    patch along the seam. Undefined normals are reported as indeterminate
    unless a separate measured discrepancy has already refuted the grade.
    """
    if (type(reverse) is not bool or type(samples_per_span) is not int
            or not 2 <= samples_per_span <= 64):
        raise ValueError("expected boolean reverse and 2..64 subdivisions per span")
    limits = dict(gap_mm=surface776._value(gap_mm, 0., 100.),
                  angle_deg=surface776._value(angle_deg, 0., 45.),
                  curvature_per_mm=surface776._value(curvature_per_mm, 0., 100.))
    a, b = surface776.validate(a), surface776.validate(b)
    knots = sorted(set(_knots(a, edge_a)) |
                   {1-x if reverse else x for x in _knots(b, edge_b)})
    events = []
    for x in knots:
        if not events or x-events[-1] > 1.e-14:
            events.append(x)
    worst = {}
    singular = []
    count = 0

    def record(name, value, evidence):
        if not math.isfinite(value):
            raise ValueError("non-finite seam measurement")
        if name not in worst or value > worst[name]["value"]:
            worst[name] = dict(evidence, value=value)

    def compare(fr, to, evidence):
        if fr is None or to is None:
            return
        record("tangent_deg", _angle(fr[0], to[0]), evidence)
        record("normal_deg", _angle(fr[1], to[1]), evidence)
        record("curvature_per_mm", _curvature(fr[2], to[2]), evidence)

    previous = None
    for lo, hi in zip(events, events[1:]):
        for i in range(samples_per_span+1):
            left = i == samples_per_span
            t = hi if left else lo+(hi-lo)*i/samples_per_span
            x, fa = _sample(a, edge_a, t, left, False, False)
            y, fb = _sample(b, edge_b, t, left, reverse, True)
            evidence = dict(t=t, side="left" if left else "right", a=x, b=y, source="seam")
            count += 1
            record("gap_mm", _norm(_sub(x["point_mm"], y["point_mm"])), evidence)
            if fa is None or fb is None:
                singular.append(dict(t=t, side=evidence["side"], a=fa is None, b=fb is None))
            compare(fa, fb, evidence)
            if i == 0 and previous is not None:
                compare(previous[0], fa, dict(evidence, source="a_knot"))
                compare(previous[1], fb, dict(evidence, source="b_knot"))
            previous = fa, fb

    peak = {k: v["value"] for k, v in worst.items()}
    g0 = peak["gap_mm"] <= limits["gap_mm"]
    g1 = g0 and max(peak.get("tangent_deg", 0.), peak.get("normal_deg", 0.)) <= limits["angle_deg"]
    g2 = g1 and peak.get("curvature_per_mm", 0.) <= limits["curvature_per_mm"]
    if singular:
        g1 = None if g1 else False
        g2 = None if g2 else False
    return dict(g0=g0, g1=g1, g2=g2, peak=peak, worst=worst, tolerances=limits,
                singular_samples=singular, samples=count, samples_per_span=samples_per_span,
                spans=len(events)-1, edge_a=edge_a, edge_b=edge_b, reverse=reverse,
                sampled_only=True, scope="control_nets",
                limitations=["matched_normalized_parameters_only",
                             "no_between_sample_guarantee", "not_an_NX_body_check"])
