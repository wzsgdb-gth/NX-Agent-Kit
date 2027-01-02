# SPDX-License-Identifier: LicenseRef-NXAK-Personal-1.1
"""Compile an open sheet of revolution to a rational surface_patch, offline.

Example in mm (radial is the start direction, poles are [radius,height]):
    plan(dict(origin=[0,0,0], axis=[0,0,1], radial=[1,0,0], angle_deg=225,
              poles=[[10,0],[13,5],[8,12]], degree=2, weights=[1,.8,1]))

U follows the signed rotation, V the clamped rational meridian. U is not
linear in angle within a span. The surface_patch channel requires four open
boundaries. No closed turns, axis contacts, caps, sewing, or solid claims.
Sampling verifies conversion only. NX must check the actual sheet, including
self-intersection and reopened geometry.
"""
import math

import surface776 as surface


def _unit(data):
    x = surface._point(data)
    length = math.sqrt(math.fsum(a*a for a in x))
    if length < 1.e-9:
        raise ValueError("zero axis or start direction")
    return [a/length for a in x]


def _cross(a, b):
    return [a[i-2]*b[i-1]-a[i-1]*b[i-2] for i in range(3)]


def _profile(spec):
    required = {"origin", "axis", "radial", "angle_deg", "poles"}
    if (type(spec) is not dict or not required <= spec.keys()
            or spec.keys()-required-{"degree", "knots", "weights"}):
        raise ValueError("expected frame, signed angle_deg and meridian poles")
    origin = surface._point(spec["origin"])
    axis, start = _unit(spec["axis"]), _unit(spec["radial"])
    if abs(math.fsum(x*y for x, y in zip(axis, start))) > 1.e-10:
        raise ValueError("radial must be perpendicular to axis")
    side = _unit(_cross(axis, start))
    start = _cross(side, axis)
    angle = surface._value(spec["angle_deg"], -360., 360.)
    if not 0 < abs(angle) < 360:
        raise ValueError("expected a nonzero open rotation below one full turn")
    poles = spec["poles"]
    if (type(poles) is not list or not 2 <= len(poles) <= 12
            or any(type(p) is not list or len(p) != 2 for p in poles)):
        raise ValueError("expected 2..12 [radius,height] meridian poles")
    poles = [(surface._value(r, .001, 10000.), surface._value(z, -10000., 10000.))
             for r, z in poles]
    if math.hypot(*(x-y for x, y in zip(poles[0], poles[-1]))) < .001:
        raise ValueError("meridian endpoints must be distinct")
    if 2*min(r for r, _ in poles)*math.sin(math.radians(abs(angle)/2)) < .001:
        raise ValueError("rotation boundaries too close")
    n = len(poles)
    weights = spec.get("weights", [1.]*n)
    if type(weights) is not list or len(weights) != n:
        raise ValueError("expected one positive weight per pole")
    weights = [surface._value(w, .01, 100.) for w in weights]
    params = {"degree_v": spec.get("degree", min(3, n-1))}
    if "knots" in spec:
        params["knots_v"] = spec["knots"]
    degree, knots = surface._direction(params, "v", n)
    return origin, axis, start, side, angle, poles, weights, degree, knots


def _meridian(poles, weights, degree, knots, t):
    """Evaluate the original homogeneous curve by de Boor, independently of the net."""
    span = len(poles)-1 if t == 1 else next(i for i, x in enumerate(knots) if x > t)-1
    work = [[poles[i][0]*weights[i], poles[i][1]*weights[i], weights[i]]
            for i in range(span-degree, span+1)]
    for level in range(1, degree+1):
        for j in range(degree, level-1, -1):
            i = span-degree+j
            f = (t-knots[i])/(knots[i+degree+1-level]-knots[i])
            work[j] = [(1-f)*x+f*y for x, y in zip(work[j-1], work[j])]
    r, h, w = work[-1]
    return r/w, h/w


def _check(net, profile, arcs, delta):
    origin, axis, start, side, _, poles, weights, degree, knots = profile
    worst, count = 0., 0
    for v in surface._samples(knots, degree):
        r, h = _meridian(poles, weights, degree, knots, v)
        for u in surface._samples(net["knots_u"], 2):
            segment = min(int(u*arcs), arcs-1)
            f = u*arcs-segment
            # Angle of the rational quadratic circle, not a linear interpolation.
            a = segment*delta+2*math.atan2(f*math.sin(delta/2), 1-f+f*math.cos(delta/2))
            expected = [o+h*z+r*(math.cos(a)*x+math.sin(a)*y)
                        for o, z, x, y in zip(origin, axis, start, side)]
            err = surface._distance(surface._evaluate(net, u, v), expected)
            if not math.isfinite(err) or err > 1.e-7:
                raise ValueError("rational net differs from revolved profile")
            worst = max(worst, err)
            count += 1
    return dict(samples=count, max_error_mm=worst)


def plan(spec):
    """Generate and check one open sheet. Does not submit or start NX."""
    profile = _profile(spec)
    origin, axis, start, side, angle, poles, weights, degree, knots = profile
    arcs = math.ceil(abs(angle)/90)
    delta = math.radians(angle)/arcs
    middle = math.cos(delta/2)
    # Tangent-intersection control points and their homogeneous weights.
    # Split into equal quadratic arcs of at most 90 degrees.
    controls = []
    for i in range(2*arcs+1):
        a, w = i*delta/2, middle if i % 2 else 1.
        controls.append(([(math.cos(a)*x+math.sin(a)*y)/w for x, y in zip(start, side)], w))
    grid = [[[o+h*z+r*d for o, z, d in zip(origin, axis, direction)]
             for direction, _ in controls] for r, h in poles]
    # A common homogeneous scale leaves the surface unchanged.
    lower, upper = .01/(min(weights)*middle), 100./max(weights)
    if lower > upper:
        raise ValueError("combined weight range cannot fit the surface channel")
    # Stay clear of the lower bound when rescaling small meridian weights.
    scale = math.sqrt(lower*upper) if lower > 1 else 1.
    net = surface.validate(dict(poles=grid, degree_u=2, degree_v=degree, knots_v=knots,
                                knots_u=[0.]*3+[i/arcs for i in range(1, arcs) for _ in range(2)]+[1.]*3,
                                weights=[[(w*k)*scale for _, k in controls] for w in weights]))
    return dict(scope="open_revolved_control_net", arc_spans=arcs, angle_deg=angle,
                conversion_check=_check(net, profile, arcs, delta), execution_verified=False,
                sampled_only=True, submitted=False, model_modified=False,
                limitations=["open_sheet_only", "no_self_intersection_check", "requires_NX_reopen"],
                submit_arguments=dict(shape="surface_patch", params=net))


def patch(spec):
    """Return only the checked surface_patch parameters."""
    return plan(spec)["submit_arguments"]["params"]
