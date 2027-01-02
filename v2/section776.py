# SPDX-License-Identifier: LicenseRef-NXAK-Personal-1.1
"""Closed line/arc sections in principal planes. Dimensions in millimetres."""
import math

import feature_plan
import outline776


def volume(p):
    points = p["vertices"]
    if not isinstance(points, list) or any(not isinstance(v, list) for v in points):
        raise ValueError("expected vertex lists")
    feature_plan.validate([("section", "add", "poly", p["axis"], p["lo"], p["hi"], points)])
    independent = outline776.describe(points)
    terms = []
    for i, end in enumerate(points):
        x, y = points[i-1][:2]
        u, v = end[:2]
        terms.append((x*v-y*u)/2)
        if len(end) == 4:
            # Circumcentre relative to start. The intermediate point determines
            # orientation, including the major segment for arcs exceeding pi.
            a, b = end[2]-x, end[3]-y
            c, d = u-x, v-y
            cross = a*d-b*c
            r2, s2 = a*a+b*b, c*c+d*d
            h = (d*r2-b*s2)/(2*cross)
            k = (a*s2-c*r2)/(2*cross)
            radius = math.hypot(h, k)
            if radius > 100000 or min(math.hypot(a,b), math.hypot(a-c,b-d)) < .001:
                raise ValueError("unstable arc")
            theta = math.atan2(k*c-h*d, radius*radius-h*c-k*d)
            if theta*cross < 0:
                theta += math.copysign(2*math.pi, cross)
            terms.append(radius*radius*(theta-math.sin(theta))/2)
    area = abs(math.fsum(terms))
    if area < 1e-6 or not math.isclose(independent["area_mm2"], area, rel_tol=1e-8, abs_tol=1e-8):
        raise ValueError("empty or inconsistent section")
    return area*(p["hi"]-p["lo"])


def create(nx, part, p):
    axis = p["axis"]
    feature_plan._prism(nx, part, axis, p["lo"], p["hi"], p["vertices"],
                        feature_plan.point(axis, 1, 0, 0))
