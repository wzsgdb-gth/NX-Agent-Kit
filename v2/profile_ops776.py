# SPDX-License-Identifier: LicenseRef-NXAK-Personal-1.1
"""Native UF holes on intact planar faces. No external input other than dimensions.

The caller owns the isolated part or a reviewed undo scope. These operations
never choose a part, save a file or fall back to a boolean approximation.
"""
import math

import solid_ops
from thread_ops776 import _centre, _close, _dot, _number, _offset, _same, _unit, _vector


_REQUIRED = {"origin", "axis", "diameter", "depth", "through"}
_FORMS = {"simple": ("SIMPLE HOLE", "SimpleHole"),
          "counterbore": ("CBORE_HOLE", "CBoreHole"),
          "countersink": ("CSUNK_HOLE", "CSunkHole")}


def _head_depth(p):
    if p["form"] != "countersink":
        return p.get("head_depth", 0.)
    return (p["head_diameter"]-p["diameter"])/(2*math.tan(math.radians(p["head_angle"]/2)))


def _tip_depth(p):
    if p.get("tip_angle", 180.) == 180.:
        return 0.
    return p["diameter"]/(2*math.tan(math.radians(p["tip_angle"]/2)))


def validate(spec):
    """Use an absolute entry centre and an inward axis normal to the local face.

    Depth in mm excludes the drill tip. Through holes must name the exact
    thickness up to the planar exit. Angles are included angles in degrees.
    Default blind bottom is flat (180 degrees). No drill tip on a through hole.
    """
    if type(spec) is not dict or not _REQUIRED <= spec.keys() or type(spec["through"]) is not bool:
        raise ValueError("invalid hole fields")
    form = spec.get("form", "simple")
    if type(form) is not str or form not in _FORMS:
        raise ValueError("invalid hole form")
    keys = _REQUIRED | {"form"}
    p = dict(form=form, origin=_vector(spec["origin"]), axis=_unit(_vector(spec["axis"])),
             through=spec["through"], diameter=_number(spec["diameter"], .1),
             depth=_number(spec["depth"], .05))
    if not p["through"]:
        keys.add("tip_angle")
        angle = _number(spec.get("tip_angle", 180.), 10.)
        if angle > 179. and angle != 180.:
            raise ValueError("invalid drill angle")
        p["tip_angle"] = angle
        if p["depth"] + _tip_depth(p) > 100000:
            raise ValueError("drill tip out of bounds")
    if form != "simple":
        secondary = "head_depth" if form == "counterbore" else "head_angle"
        keys.update(("head_diameter", secondary))
        p["head_diameter"] = _number(spec.get("head_diameter"), p["diameter"]+.05)
        p[secondary] = _number(spec.get(secondary), .01)
        if secondary == "head_angle" and not 10. <= p[secondary] <= 179.:
            raise ValueError("invalid countersink angle")
        if not .01 <= _head_depth(p) <= p["depth"]-.01:
            raise ValueError("head must leave a cylindrical bore")
    if spec.keys() - keys:
        raise ValueError("unexpected hole fields")
    return p


def _volume(p):
    r = p["diameter"]/2
    big = p.get("head_diameter", p["diameter"])/2
    excess = big*big - r*r
    if p["form"] == "countersink":
        excess = (big-r)*(big+2*r)/3
    return math.pi*(r*r*(p["depth"]+_tip_depth(p)/3) + excess*_head_depth(p))


def _context(nx, session):
    part = session.Parts.Work
    display = session.Parts.Display
    if (not part or not display or display.Tag != part.Tag or part.ComponentAssembly.RootComponent
            or part.PartUnits != nx.BasePart.Units.Millimeters):
        raise ValueError("expected a standalone displayed metric part")
    bodies = list(part.Bodies)
    if len(bodies) != 1 or not bodies[0].IsSolidBody:
        raise ValueError("expected a single solid")
    return part, bodies[0], nx.UF.UFSession.GetUFSession()


def _at(p, t):
    return _offset(p["origin"], p["axis"], t)


def _support(m, body, p, end=False):
    point = _at(p, p["depth"] if end else 0.)
    sign = 1 if end else -1
    matches = []
    for face in body.GetFaces():
        kind, loc, axis, _, _, _, _ = m.AskFaceData(face.Tag)
        if (kind == 22 and _close(abs(_dot(axis, p["axis"])), 1., 1e-8)
                and _close(_dot(loc, axis), _dot(point, axis))
                and m.AskPointContainment(point, face.Tag) == 1):
            matches.append(face.Tag)
    if (len(matches) != 1
            or m.AskPointContainment(_offset(point, p["axis"], -.005*sign), body.Tag) != 1
            or m.AskPointContainment(_offset(point, p["axis"], .005*sign), body.Tag) != 2):
        raise ValueError("expected an intact planar entry or exit normal to the hole axis")
    return matches[0]


def _tip(p):
    # UF specifies zero for a flat bottom. For through holes the tip is ignored.
    return p["tip_angle"] if _tip_depth(p) else 0.


def _check_parameters(feature, values, p):
    fields = {
        "simple": ["diameter", "depth", "tip_angle"],
        "counterbore": ["head_diameter", "diameter", "head_depth", "depth", "tip_angle"],
        "countersink": ["head_diameter", "diameter", "depth", "head_angle", "tip_angle"],
    }[p["form"]]
    if len(values) != len(fields)+1 or values[-1] != int(p["through"]):
        raise ValueError("hole depth mode mismatch")
    expressions = {e.Name: e.Value for e in feature.GetExpressions()}
    for field, raw in zip(fields, values):
        if p["through"] and field in ("depth", "tip_angle"):
            continue
        key = raw.partition("=")[0].strip()
        expected = _tip(p) if field == "tip_angle" else p[field]
        if key not in expressions or not _close(expressions[key], expected, 1e-6):
            raise ValueError("hole expression mismatch: " + field)


def _check_profile(nx, uf, feature, body, p):
    m = uf.Modeling
    faces = [(face, m.AskFaceData(face.Tag)) for face in feature.GetFaces()]
    cylinders = [(p["diameter"]/2, _head_depth(p), p["depth"])]
    other = []
    if p["form"] == "counterbore":
        cylinders.append((p["head_diameter"]/2, 0., _head_depth(p)))
        other.append(22)
    elif p["form"] == "countersink":
        other.append(17)
    if not p["through"]:
        other.append(17 if _tip_depth(p) else 22)
    if sorted(data[0] for _, data in faces) != sorted([16]*len(cylinders)+other):
        raise ValueError("interrupted or incomplete hole faces")
    for radius, start, end in cylinders:
        walls = [fc for fc, v in faces if v[0] == 16 and _close(v[4], radius) and v[6] == -1]
        if len(walls) != 1:
            raise ValueError("hole cylinder mismatch")
        circles = [_centre(nx, uf, e, radius, p["axis"]) for e in walls[0].GetEdges()]
        if (len(circles) != 2 or None in circles
                or not all(any(_same(c, _at(p, t)) for c in circles) for t in (start, end))):
            raise ValueError("hole position or extent mismatch")
    # Check axial breakthrough independently from UF's through flag.
    bottom = p["depth"] + _tip_depth(p)
    if (m.AskPointContainment(_at(p, bottom-.005), body.Tag) != 2
            or m.AskPointContainment(_at(p, bottom+.005), body.Tag) != (2 if p["through"] else 1)):
        raise ValueError("hole bottom material mismatch")


def verify(nx, session, spec):
    """Find a unique live native feature and recheck expressions and remaining geometry."""
    p = validate(spec)
    part, body, uf = _context(nx, session)
    kind, suffix = _FORMS[p["form"]]
    m = uf.Modeling
    matches = [ft for ft in part.Features if ft.FeatureType == kind and not ft.Suppressed
               and _same(m.AskFeatLocation(ft.Tag), p["origin"])
               and _same(m.AskFeatDirection(ft.Tag)[0], p["axis"])]
    if len(matches) != 1:
        raise ValueError("missing or ambiguous native hole")
    feature = matches[0]
    reader = getattr(uf.ModlFeatures, "Ask" + suffix + "Parms")
    _check_parameters(feature, reader(feature.Tag, 0), p)
    _check_profile(nx, uf, feature, body, p)
    return dict(kind="profile_hole", spec=p, native_type=kind, verified=True,
                head_depth_mm=_head_depth(p), tip_depth_mm=_tip_depth(p),
                expected_removed_mm3=_volume(p))


def apply(nx, session, spec):
    """Make one native hole with local rollback on any failed postcondition."""
    p = validate(spec)
    part, body, uf = _context(nx, session)
    entry = _support(uf.Modeling, body, p)
    exit_face = _support(uf.Modeling, body, p, True) if p["through"] else 0
    if not p["through"] and uf.Modeling.AskPointContainment(
            _at(p, p["depth"] + _tip_depth(p) + .005), body.Tag) != 1:
        raise ValueError("blind hole exceeds available stock")
    create = getattr(uf.ModlFeatures, "Create" + _FORMS[p["form"]][1], None)
    if not callable(create):
        raise RuntimeError("native hole API unavailable")
    dims = [solid_ops.length(p[name]) for name in (
        "diameter", "depth", "head_diameter", "head_depth", "head_angle") if name in p]
    before = solid_ops.measure(uf, body)["volume_mm3"]
    mark = session.SetUndoMark(nx.Session.MarkVisibility.Invisible, "NXAK native hole")
    try:
        tag = create(p["origin"], p["axis"], *dims, solid_ops.length(_tip(p)), entry, exit_face)
        if not tag or session.Parts.Work.Tag != part.Tag:
            raise RuntimeError("native hole creation or work part changed")
        report = verify(nx, session, p)
        after = solid_ops.measure(uf, _context(nx, session)[1])["volume_mm3"]
        loss = before-after
        if loss <= 0 or not math.isclose(loss, _volume(p), rel_tol=1e-5, abs_tol=1e-5):
            raise RuntimeError("hole removed volume mismatch, check for intersections")
        report["measured_removed_mm3"] = loss
    except Exception:
        session.UndoToMark(mark, None)
        session.DeleteUndoMark(mark, None)
        raise
    session.DeleteUndoMark(mark, None)
    return report
