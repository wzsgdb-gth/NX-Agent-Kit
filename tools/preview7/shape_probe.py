"""Read a single solid's analytic surfaces in absolute part coordinates (NX Python 3.7)."""
import math

# UF_MODL_ask_face_data surface type codes, distinct from NXOpen.Face.FaceType.
CYLINDER = 16
PLANE = 22


def _numbers(values, size):
    if (not isinstance(values, (list, tuple)) or len(values) != size
            or any(type(n) not in (int, float) or not math.isfinite(n) for n in values)):
        raise ValueError("invalid geometric data")
    return list(values)


def _bounds(values):
    box = _numbers(values, 6)
    if any(box[i] >= box[i + 3] for i in range(3)):
        raise ValueError("invalid bounds")
    return box


def _unit(values):
    direction = _numbers(values, 3)
    scale = max(map(abs, direction))
    if not scale:
        raise ValueError("zero axis")
    scaled = [v / scale for v in direction]
    length = math.sqrt(sum(v * v for v in scaled))
    return [v / length for v in scaled]


def geometry(part, uf):
    """Preserve face order and axis sign. Orientation describes the surface normal."""
    body = None
    for candidate in part.Bodies:
        if body is not None or not candidate.IsSolidBody:
            raise ValueError("expected one solid")
        body = candidate
    if body is None:
        raise ValueError("missing solid")
    bounds = _bounds(uf.ModlGeneral.AskBoundingBox(body.Tag))
    planes = []
    cylinders = []
    for face in body.GetFaces():
        kind, point, axis, box, radius, _, orientation = uf.Modeling.AskFaceData(face.Tag)
        if kind == PLANE:
            planes.append({"axis": _unit(axis), "point": _numbers(point, 3)})
        elif kind == CYLINDER:
            if (type(radius) not in (float, int) or not math.isfinite(radius) or radius <= 0
                    or type(orientation) is not int or orientation not in (-1, 1)):
                raise ValueError("invalid cylinder")
            cylinders.append({"axis": _unit(axis), "point": _numbers(point, 3),
                              "radius": float(radius), "bounds": _bounds(box),
                              "orientation": orientation})
        else:
            raise ValueError("unsupported surface")
    if not planes and not cylinders:
        raise ValueError("missing solid faces")
    return {"bounds": bounds, "cylinders": cylinders, "planes": len(planes), "plane_data": planes}
