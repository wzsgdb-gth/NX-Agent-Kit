"""Kart Master display details, in millimetres. Positive Y points at the nose.

The nominal envelope, axle spacing, two 12 mm bores, cross-hole row and
wheel diameters follow the drawing. Seat relief, spoke pocket depths,
lower recess and transitions are visual approximations. The M30 feature
is represented by its smooth nominal envelope, without a helical thread.
"""
import math


def _spokes(y, z, arm, half_width, angle):
    """Return a single four-lobed pocket with circular end caps."""
    a, r = arm, half_width
    c, s = math.cos(angle), math.sin(angle)

    def p(u, v):
        return (round(y + c*u - s*v, 9), round(z + s*u + c*v, 9))

    return [p(a, -r), p(a, r) + p(a+r, 0), p(r, r), p(r, a),
            p(-r, a) + p(0, a+r), p(-r, r), p(-a, r),
            p(-a, -r) + p(-a-r, 0), p(-r, -r), p(-r, -a),
            p(r, -a) + p(0, -a-r), p(r, -r)]


def _round_pad():
    # 42 x 21, R4 corners. Keep the wheel support outside the two drills.
    k = math.sqrt(8)
    return [(0, 18), (17, 18), (21, 22, 17+k, 22-k), (21, 35),
            (17, 39, 17+k, 35+k), (-17, 39), (-21, 35, -17-k, 35+k),
            (-21, 22), (-17, 18, -17-k, 22-k)]


def build():
    """Attach to a centre plate at Z=15 with axle stubs ending at X=±37."""
    steps = []
    for stage, y, arm, r, angle in (
            ("Rear wheels", 27.5, 6., 3.25, 0.),
            ("Front wheels", 103.5, 7.07, 2.75, math.pi/4)):
        for side in (-1, 1):
            def extent(start, end):
                return (start, end) if side == 1 else (-end, -start)

            steps.append((stage, "add", "cyl", "X", *extent(34, 49), y, 12.5, 12.5))
            steps.append((stage, "cut", "cyl", "X", *extent(47, 50), y, 12.5, 10))
            steps.append((stage, "cut", "poly", "X", *extent(43, 50),
                          _spokes(y, 12.5, arm, r, angle)))
            steps.append((stage, "cut", "cyl", "X", *extent(39, 50), y, 12.5, 2.5))

    stage = "Seat and twin bores"
    steps.append((stage, "add", "poly", "Z", 14, 35.5, _round_pad()))
    # Side section. R10 at the headrest and R28 at the footwell.
    steps.append((stage, "add", "poly", "X", -17, 17, [
        (34, 14), (78, 14), (78, 53.5-math.sqrt(588)),
        (64, 25.5, 71, 53.5-math.sqrt(735)), (49, 25.5),
        (39, 35.5, 49-math.sqrt(50), 35.5-math.sqrt(50)), (34, 35.5)]))
    steps.append((stage, "cut", "poly", "Z", 30.5, 37, [
        (0, 20), (11, 20), (11, 35, 18.5, 27.5), (-11, 35),
        (-11, 20, -18.5, 27.5)]))
    for x in (-11, 11):
        steps.append((stage, "cut", "cyl", "Z", -1, 38, x, 27.5, 6))

    stage = "Nose and tapered rib"
    k = 4 * math.sqrt(2)
    steps.append((stage, "add", "poly", "Z", 14, 31.5, [
        (-15, 76), (15, 76), (15, 121.5), (7, 129.5, 7+k, 121.5+k),
        (-7, 129.5), (-15, 121.5, -7-k, 121.5+k)]))
    steps.append((stage, "add", "poly", "Z", 30, 44, [
        (-14, 82), (14, 82), (14, 85), (10.5, 94, 11.6, 89.3),
        (7, 129.5), (-7, 129.5), (-10.5, 94), (-14, 85, -11.6, 89.3)]))
    def slope(y):
        return 31.5 + (129.5-y)*math.tan(math.radians(15))

    steps.append((stage, "cut", "poly", "X", -16, 16, [
        (81, slope(81)), (131, slope(131)), (131, 48), (81, 48)]))

    stage = "Three cross drills"
    steps.append((stage, "add", "poly", "X", -17.5, 17.5, [
        (74.5, 22), (84.5, 22), (84.5, 47.5), (76, 47.5), (74.5, 46)]))
    for z in (26.5, 34.5, 42.5):
        steps.append((stage, "cut", "cyl", "X", -18, 18, 79.5, z, 2.5))

    stage = "Underside relief"
    steps.append((stage, "cut", "cyl", "Z", -1, 17.5, 0, 58.5, 15))
    steps.append((stage, "cut", "poly", "Z", -1, 17.5, [
        (-7.5, 58.5), (7.5, 58.5), (7.5, 91), (-7.5, 91, 0, 98.5)]))
    return steps
