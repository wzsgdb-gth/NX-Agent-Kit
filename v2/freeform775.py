# SPDX-License-Identifier: LicenseRef-NXAK-Personal-1.1
"""A bicubic Bezier roof over [0,length] x [0,width], with base at Z=0.

heights[j][i] is a *control* height in mm at (length*i/3,width*j/3),
not an interpolated sample. Values are passed separately from trusted C#.
"""
import math


def validate(length, width, heights, resolve=float):
    """Flatten to [length, width, z00, z01, ..., z33] in Y-major order."""
    if (type(heights) is not list or len(heights) != 4 or
            any(type(row) is not list or len(row) != 4 for row in heights)):
        raise ValueError("expected a 4 x 4 height control grid")

    def dimension(raw):
        # The default path accepts only JSON numbers, never numeric strings.
        value = raw if resolve is float else resolve(raw)
        if type(value) not in (int, float) or not 0.1 <= value <= 100000:
            raise ValueError("expected a dimension in [0.1, 100000] mm")
        return float(value)

    values = [dimension(length), dimension(width)]
    z = [dimension(h) for row in heights for h in row]
    # With uniform XY control spacing, an affine height field corresponds
    # exactly to a planar patch. A bilinear saddle must still be accepted.
    if all(abs(z[4*j+i] - z[0] - i*(z[1]-z[0]) - j*(z[4]-z[0])) <= 1e-9
           for j in range(4) for i in range(4)):
        raise ValueError("freeform roof must be nonplanar")
    return values + z


def volume(values):
    """Exact mm³ for the validated, uncut stock.

    The Bezier basis reproduces linear X=L*u, Y=W*v, so the projected
    Jacobian is L*W. Each cubic Bernstein polynomial integrates to 1/4
    over [0,1]. Each tensor-product height thus contributes L*W*z/16.
    """
    if len(values) != 18:
        raise ValueError("expected two dimensions and sixteen heights")
    return values[0]*values[1]*math.fsum(values[2:])/16


def _peak(rows):
    """Bracket the highest Z using convex hulls of subdivided Bezier patches."""
    def split(row):
        a, b, c, d = row
        mid = (a+3*b+3*c+d)/8
        return (a, (a+b)/2, (a+2*b+c)/4, mid), (mid, (b+2*c+d)/4, (c+d)/2, d)

    def curvature(net):
        return max(abs(a-2*b+c) for row in net for a,b,c in zip(row, row[1:], row[2:]))

    best = 0.
    stack = [rows]
    for _ in range(65536):
        if not stack:
            return best
        patch = stack.pop()
        best = max(best, patch[0][0], patch[0][-1], patch[-1][0], patch[-1][-1])
        if max(map(max, patch)) <= best + .0001:
            continue
        # Concentrate splits along the axis with larger second differences.
        transposed = list(zip(*patch))
        if curvature(transposed) > curvature(patch):
            patch = transposed
        children = zip(*(split(row) for row in patch))
        stack.extend(sorted(children, key=lambda p: max(map(max, p))))
    raise ValueError("roof height did not converge")


def _vector(row, n):
    return (type(row) is list and len(row) == n and
            all(type(v) in (float, int) and -1e8 <= v <= 1e8 for v in row))


def _roof_error(values, face):
    grid = face.get("grid")
    if (face.get("kind") != "Parametric" or face.get("uf_type") != 43
            or type(grid) is not list or len(grid) != 25
            or not all(_vector(p, 3) for p in grid)):
        return None
    length, width = values[:2]

    # UV may be exchanged or reversed. All points must follow one common
    # orientation of the complete lattice, including the four corners.
    def matches(swap, flip_x, flip_y):
        for k, (x, y, _) in enumerate(grid):
            i, j = divmod(k, 5)
            if swap:
                i, j = j, i
            if (abs(x-length*(4-i if flip_x else i)/4) > .001
                    or abs(y-width*(4-j if flip_y else j)/4) > .001):
                return False
        return True

    if not any(matches(a,b,c) for a in range(2) for b in range(2) for c in range(2)):
        return None

    def basis(t):
        return (1-t)**3, 3*t*(1-t)**2, 3*t*t*(1-t), t**3

    def height(x, y):
        u, v = basis(x/length), basis(y/width)
        return math.fsum(values[2+4*j+i]*u[i]*v[j] for j in range(4) for i in range(4))

    return max(abs(height(x,y)-z) for x,y,z in grid)


def comparison(values, survey):
    """Compare an uncut roof stock against independent reopened measurements."""
    if type(values) not in (list, tuple) or len(values) != 18:
        raise ValueError("expected two dimensions and sixteen heights")
    rows = [list(values[k:k+4]) for k in range(2,18,4)]
    values = validate(values[0], values[1], rows)
    expected = volume(values)
    size = values[:2] + [_peak(rows)]
    result = dict(ok=False, expected_volume_mm3=expected, expected_size_mm=size,
                  actual_volume_mm3=None, actual_size_mm=None, max_grid_error_mm=None)
    if type(survey) is not dict:
        return result
    bounds = survey.get("bounds_mm")
    actual = survey.get("volume_mm3")
    faces = survey.get("faces")
    if (survey.get("units") != "mm" or type(survey.get("body_count")) is not int
            or survey["body_count"] != 1 or type(survey.get("consistency_faults")) is not int
            or survey["consistency_faults"] != 0 or not _vector(bounds, 6)
            or type(actual) not in (float, int) or not 0 < actual <= 1e17
            or type(faces) is not list or len(faces) != 6
            or not all(type(f) is dict for f in faces)):
        return result
    measured = [bounds[i+3]-bounds[i] for i in range(3)]
    result.update(actual_size_mm=measured, actual_volume_mm3=actual)
    errors = [_roof_error(values, face) for face in faces]
    errors = [e for e in errors if e is not None]
    result["max_grid_error_mm"] = min(errors, default=None)
    if sum(e <= .001 for e in errors) == 1:
        result["ok"] = (all(abs(x) <= .001 for x in bounds[:3])
                        and all(abs(a-b) <= .001 for a,b in zip(size, measured))
                        and math.isclose(actual, expected, rel_tol=1e-6,
                                         abs_tol=min(.001, expected*1e-4)))
    return result


def verify(values, survey):
    """Fail closed on invalid design data or missing inspection evidence."""
    try:
        return comparison(values, survey)["ok"]
    except ValueError:
        return False
