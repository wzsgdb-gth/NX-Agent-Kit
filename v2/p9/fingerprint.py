"""Order-independent change detection for validated, single-solid P9 snapshots.

Schema 1 describes bounds and incidence, not the full B-rep. An equal fingerprint
does not authorize reusing a previous NX tag or applying edits to another part.
"""

import hashlib
import json
import math


def _digest(value):
    data = json.dumps(value, allow_nan=False, separators=(",", ":")).encode("ascii")
    return hashlib.sha256(data).hexdigest()


def _rounded(value):
    # Keep six decimal places in mm (as in solid_ops). Collapse signed zero and
    # make integer and floating-point JSON inputs compare the same.
    return round(float(value), 6) or 0.0


def _bounds(item):
    return [_rounded(x) for x in item["bounds_mm"]]


def _face_label(face):
    fields = [face["kind"], _bounds(face)]
    if face["kind"] == "cylinder":
        axis = face["axis"]
        length = math.hypot(*axis)
        if not math.isfinite(length) or length == 0:
            raise ValueError("Invalid cylinder axis")
        # A line is unchanged by reversing its direction. Choose the sign after
        # quantization so small perturbations near zero do not flip the axis.
        unit = [_rounded(v / length) for v in axis]
        if next(v for v in unit if v) < 0:
            unit = [-v if v else 0.0 for v in unit]
        fields.extend((unit, _rounded(face["radius_mm"]), face["internal"]))
    return _digest(fields)


def geometry_fingerprint(snapshot: dict) -> str:
    """Return a SHA-256 hex summary, independent of enumeration and local IDs.

    Feed validated schema-1 data. Six-place rounding suppresses typical numeric
    noise but is not a tolerance test at rounding boundaries. Neighborhoods
    cannot distinguish every possible rewiring of identical geometric labels.
    """
    if snapshot["schema"] != 1 or snapshot["units"] != "mm":
        raise ValueError("Expected schema 1 in millimeters")
    edges = {
        edge["id"]: _digest([edge["kind"], _bounds(edge)])
        for edge in snapshot["edges"]
    }
    incident = {key: [] for key in edges}
    faces = []
    for face in snapshot["faces"]:
        # Include the surrounding edges in each face label before resolving
        # adjacency, so faces with equal bounds can still be distinguished.
        label = _digest([_face_label(face), sorted(edges[k] for k in face["edge_ids"])])
        faces.append(label)
        for key in face["edge_ids"]:
            incident[key].append(label)
    adjacency = [_digest([label, sorted(incident[k])]) for k, label in edges.items()]
    return _digest(["p9-mm-v1", _bounds(snapshot), sorted(faces), sorted(adjacency)])
