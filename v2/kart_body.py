"""Kart Master display chassis. Millimetres, XY plan, rear lip at Y=0."""

import math


def _round(vertices):
    """Return tangent points and true three-point arcs for inside/outside corners."""
    corners = []
    for i, (x, y, r) in enumerate(vertices):
        if not r:
            corners.append(((x, y), None))
            continue
        rays = []
        for other in (vertices[i - 1], vertices[(i + 1) % len(vertices)]):
            dx, dy = other[0] - x, other[1] - y
            length = math.hypot(dx, dy)
            rays.append((dx / length, dy / length))
        (a, b), (c, d) = rays
        half = math.acos(a*c + b*d) / 2
        offset = r / math.tan(half)
        scale = (r / math.sin(half) - r) / math.hypot(a+c, b+d)
        corners.append(((x+a*offset, y+b*offset),
                        (x+c*offset, y+d*offset, x+(a+c)*scale, y+(b+d)*scale)))
    points = []
    for entry, arc in corners:
        points.append(entry)
        if arc:
            points.append(arc)
    return points


def _both(right):
    return _round(right + [(-x, y, r) for x, y, r in reversed(right)])


def build():
    """Independent display approximation. The seat module cuts the two H7 bores."""
    # The 46 wide backbone carries the side pods and narrows at the nose.
    floor = _both([(23, 4, 0), (23, 50, 4), (49, 50, 4), (49, 83.5, 4),
                   (23, 83.5, 4), (23, 129, 3), (17, 129, 2), (17, 144.5, 0)])
    ops = [("Chassis", "add", "poly", "Z", 5, 15, floor)]
    for sign in (-1, 1):
        pad = _round([(sign*x, y, 4) for x, y in
                      ((23, 50), (49, 50), (49, 83.5), (23, 83.5))])
        ops.append(("Side pods", "add", "poly", "Z", 14, 22, pad))
        lo, hi = sorted((sign*22, sign*51))
        ops.append(("Side pods", "cut", "cyl", "X", lo, hi, 66.75, 34, 17))
        # Shallow side channels stop before both wheel mountings.
        channel = _round([(sign*x, y, 1.5) for x, y in
                          ((17.5, 36), (21.5, 36), (21.5, 95), (17.5, 95))])
        ops.append(("Side pods", "cut", "poly", "Z", 10, 16, channel))

    for y in (27.5, 103.5):
        for lo, hi in ((-37, -20), (20, 37)):
            ops.append(("Axle bridges", "add", "cyl", "X", lo, hi, y, 12.5, 6))

    rear = _both([(49, 0, 8), (49, 9, 0), (44, 9, 0), (44, 5, 2)])
    ops.append(("Rear bumper", "add", "poly", "Z", 4, 23, rear))

    slope = math.tan(math.radians(15))
    # The inner contour runs in reverse around the return lips.
    right = [(40.5, 121, 0), (49, 121, 0), (49, 148 - 29*slope, 9.5),
             (20, 148, 20)]
    outline = right + [(-x, y, r) for x, y, r in reversed(right)]
    inside = [(40.5, 129.5, 0), (44, 129.5, 0),
              (44, 143 - (44-19.34)*slope, 4.5), (19.34, 143, 12)]
    outline.extend([(-x, y, r) for x, y, r in inside] + list(reversed(inside)))
    ops.append(("Front bumper", "add", "poly", "Z", 4, 24, _round(outline)))
    # Shallow step around the nose. Preserve the recessed return lips.
    groove = [(51, 119, 0), (51, 151, 0), (-51, 151, 0), (-51, 119, 0)]
    rim = [(47, 119, 0), (47, 146 - 27*slope, 7.5), (20, 146, 18)]
    groove.extend([(-x, y, r) for x, y, r in rim] + list(reversed(rim)))
    ops.append(("Front bumper", "cut", "poly", "Z", 19, 26, _round(groove)))
    return ops
