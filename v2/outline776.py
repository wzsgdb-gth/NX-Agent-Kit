# SPDX-License-Identifier: LicenseRef-NXAK-Personal-1.1
"""Analytic metric geometry for one simple feature_plan loop and round holes.

Points mark incoming edge ends. A four-value point includes an intermediate
point on that arc. The closing edge to the first vertex is a line. Margins
are geometric clearances, not manufacturing tolerances or NX execution proof.
"""
import math


_EPS = 1e-7  # mm, contact tolerance; distinct from the .001 mm minimum chord
_TAU = 2 * math.pi


def _row(row, sizes):
    if (type(row) not in (tuple, list) or len(row) not in sizes or
            any(type(n) not in (int, float) or not -10000 <= n <= 10000 for n in row)):
        raise ValueError("expected finite planar coordinates in mm")
    return tuple(map(float, row))


def _sub(p, q):
    return p[0]-q[0], p[1]-q[1]


def _at(p, direction, t):
    return p[0]+direction[0]*t, p[1]+direction[1]*t


def _left(p):
    return -p[1], p[0]


def _dot(p, q):
    return p[0]*q[0]+p[1]*q[1]


def _cross(p, q):
    return p[0]*q[1]-p[1]*q[0]


def _dist(p, q):
    return math.hypot(*_sub(p, q))


class _Edge:
    def __init__(self, a, end):
        self.a, self.b = a, end[:2]
        chord = _sub(self.b, a)
        length = math.hypot(*chord)
        if length < .001:
            raise ValueError("short edge")
        self.length = length
        self.unit = (chord[0]/length, chord[1]/length)
        self.arc = len(end) == 4
        self.segment = 0.
        self.extrema = []
        if not self.arc:
            return
        self.mid = end[2:]
        middle = _sub(self.mid, a)
        det = _cross(middle, chord)
        if abs(det) < 1e-7 or min(_dist(self.mid, p) for p in (a, self.b)) < .001:
            raise ValueError("degenerate arc")
        # Solve in coordinates relative to the start to limit cancellation.
        t = _dot(middle, _left(self.unit))
        h = (_dot(middle, middle)-_dot(middle, chord))/(2*t)
        local = _at((chord[0]/2, chord[1]/2), _left(self.unit), h)
        self.c = _at(a, local, 1)
        self.r = math.hypot(*local)
        if not .001 <= self.r <= 100000:
            raise ValueError("unstable arc")
        self.start = math.atan2(-local[1], -local[0])
        self.sign = 1 if det > 0 else -1
        minor = 2*math.atan2(length/2, abs(h))
        self.sweep = _TAU-minor if h*self.sign < 0 else minor
        self.length = self.r*self.sweep
        # The circular segment correction to shoelace area is signed.
        delta = self.sweep
        if delta < .01:
            residual = delta**3*(1/6-delta**2/120+delta**4/5040)
        else:
            residual = delta-math.sin(delta)
        self.segment = self.sign*self.r**2*residual/2
        for i, direction in enumerate(((1,0),(0,1),(-1,0),(0,-1))):
            turn = self.turn(i*math.pi/2)
            if 0 < turn < self.sweep:
                self.extrema.append((turn, _at(self.c, direction, self.r), i))

    def turn(self, angle):
        return ((angle-self.start)*self.sign) % _TAU

    def covers(self, point):
        """Point already lies on the circle, up to numerical roundoff."""
        dx, dy = _sub(point, self.c)
        angle = self.turn(math.atan2(dy, dx))
        return min(angle-self.sweep, _TAU-angle)*self.r <= _EPS

    def tangent(self, point):
        if not self.arc:
            return self.unit
        x, y = _sub(point, self.c)
        return -self.sign*y/self.r, self.sign*x/self.r

    def distance(self, p):
        if not self.arc:
            t = max(0., min(self.length, _dot(_sub(p, self.a), self.unit)))
            return _dist(p, _at(self.a, self.unit, t))
        if self.covers(p):
            return abs(_dist(p, self.c)-self.r)
        return min(_dist(p, self.a), _dist(p, self.b))

    def crossings(self, point):
        """Positive horizontal ray, half-open y intervals to count joints once."""
        x, y = point
        if not self.arc:
            if (self.a[1] > y) == (self.b[1] > y):
                return 0
            return int(self.a[0]+(y-self.a[1])*self.unit[0]/self.unit[1] > x)
        # Break only at top and bottom. Each interval is y-monotone and
        # the midpoint determines which analytic root belongs to that side.
        cuts = [(0., self.a[1]), (self.sweep, self.b[1])]
        cuts.extend((t, p[1]) for t, p, i in self.extrema if i % 2)
        cuts.sort()
        dy = abs(y-self.c[1])
        dx = math.sqrt(max(0., (self.r-dy)*(self.r+dy)))
        result = 0
        for (start, lo), (stop, hi) in zip(cuts, cuts[1:]):
            if (lo > y) != (hi > y):
                side = math.cos(self.start+self.sign*(start+stop)/2)
                result += self.c[0]+math.copysign(dx, side) > x
        return result


def _intersections(a, b):
    """End contacts, collinear overlaps and coincident arcs are checked separately."""
    if a.arc and not b.arc:
        a, b = b, a
    if not b.arc:
        det = _cross(a.unit, b.unit)
        if det:
            diff = _sub(b.a, a.a)
            t, u = _cross(diff, b.unit)/det, _cross(diff, a.unit)/det
            if 0 <= t <= a.length and 0 <= u <= b.length:
                yield _at(a.a, a.unit, t)
        return
    if not a.arc:
        delta = _sub(b.c, a.a)
        proj = _dot(delta, a.unit)
        d = abs(_cross(delta, a.unit))
        if d > b.r+_EPS:
            return
        gap = math.sqrt(max(0., (b.r-d)*(b.r+d)))
        for t in (proj-gap, proj+gap):
            if -_EPS <= t <= a.length+_EPS:
                pt = _at(a.a, a.unit, t)
                if b.covers(pt):
                    yield pt
        return
    d = _dist(a.c, b.c)
    if d <= _EPS:
        if abs(a.r-b.r) <= _EPS and (a.covers(b.mid) or b.covers(a.mid)):
            raise ValueError("coincident arcs overlap")
        return
    if d > a.r+b.r+_EPS or d < abs(a.r-b.r)-_EPS:
        return
    direction = tuple(k/d for k in _sub(b.c, a.c))
    t = (d+(a.r-b.r)*(a.r+b.r)/d)/2
    base = _at(a.c, direction, t)
    gap = math.sqrt(max(0., (a.r-t)*(a.r+t)))
    for sign in (-1, 1):
        p = _at(base, _left(direction), sign*gap)
        if a.covers(p) and b.covers(p):
            yield p


def _joint(a, b):
    """The shared endpoint is a known root. Reflect it to find the other.

    Avoid recomputing both roots by subtracting almost equal squared radii
    close to a smooth joint. Collinear overlaps are caught by endpoint tests.
    """
    q = a.b
    u, v = a.tangent(q), b.tangent(q)
    if abs(_cross(u, v)) <= 1e-10 and _dot(u, v) < 0:
        raise ValueError("backtracking joint")
    if not a.arc and not b.arc:
        return
    if a.arc and b.arc:
        d = _dist(a.c, b.c)
        if d <= _EPS:
            # Same circle. A second contact requires either a reversal or
            # another endpoint on the other arc, both already checked.
            return
        normal = _left(tuple(n/d for n in _sub(b.c, a.c)))
        p = _at(q, normal, 2*_dot(_sub(a.c, q), normal))
        overlap = a.covers(p) and b.covers(p)
    else:
        arc, line = (a, b) if a.arc else (b, a)
        p = _at(q, line.unit, 2*_dot(_sub(arc.c, q), line.unit))
        overlap = line.distance(p) <= _EPS and arc.covers(p)
    if overlap and _dist(q, p) > _EPS:
        raise ValueError("intersecting adjacent edges")


def _simple(edges):
    for i, first in enumerate(edges):
        for j in range(i+1, len(edges)):
            a, b = first, edges[j]
            if i == 0 and j == len(edges)-1:
                a, b = b, a
            adjacent = j == i+1 or (i == 0 and j == len(edges)-1)
            # A legitimate joint permits just one endpoint, not a reversal.
            if adjacent:
                points = ((a.a, b), (b.b, a))
            else:
                points = ((a.a, b), (a.b, b), (b.a, a), (b.b, a))
            if any(edge.distance(p) <= _EPS for p, edge in points):
                raise ValueError("boundary contact or overlap")
            if adjacent:
                _joint(a, b)
            elif next(_intersections(a, b), None) is not None:
                raise ValueError("self-intersecting outline")


def describe(vertices, holes=()):
    """Return unsigned gross/net area, outer perimeter, bounds and clearances."""
    if type(vertices) not in (tuple, list) or not 3 <= len(vertices) <= 150:
        raise ValueError("expected 3..150 vertices")
    if type(holes) not in (tuple, list) or len(holes) > 128:
        raise ValueError("expected at most 128 round holes")
    rows = [_row(p, (2, 4) if i else (2,)) for i, p in enumerate(vertices)]
    edges = [_Edge(rows[i-1][:2], p) for i, p in enumerate(rows)]
    _simple(edges)
    origin = edges[0].a
    terms = [_cross(_sub(e.a, origin), _sub(e.b, origin))/2 for e in edges]
    signed = math.fsum(terms+[e.segment for e in edges])
    if abs(signed) < 1e-6:
        raise ValueError("empty outline")
    points = [e.a for e in edges] + [p for e in edges for _, p, _ in e.extrema]
    u, v = zip(*points)
    circles, margins = [], []
    gap = None
    for item in holes:
        x, y, radius = _row(item, (3,))
        if radius <= .001:
            raise ValueError("invalid hole radius")
        center = (x, y)
        margin = min(e.distance(center) for e in edges)-radius
        if margin <= _EPS or sum(e.crossings(center) for e in edges) % 2 != 1:
            raise ValueError("outside or interfering hole")
        for p, r in circles:
            distance = _dist(p, center)-r-radius
            if distance <= _EPS:
                raise ValueError("interfering holes")
            gap = distance if gap is None else min(gap, distance)
        circles.append((center, radius))
        margins.append(margin)
    net = abs(signed)-math.fsum(math.pi*r*r for _, r in circles)
    if net < 1e-6:
        raise ValueError("empty section")
    return dict(bounds=[min(u), min(v), max(u), max(v)], area_mm2=abs(signed),
                net_area_mm2=net, perimeter_mm=math.fsum(e.length for e in edges),
                orientation="ccw" if signed > 0 else "cw", hole_margins_mm=margins,
                min_edge_margin_mm=min(margins) if margins else None, min_hole_gap_mm=gap)
