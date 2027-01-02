# SPDX-License-Identifier: LicenseRef-NXAK-Personal-1.1
"""Single-plane offset of an isolated metric PRT copy. Never opens or saves a file.

The caller authenticates the source digest and creates the exclusive job copy
before opening it. This module rechecks the work part and edits only the copy.
"""
import math
import os
from pathlib import Path
import re
import stat

import solid_ops


def _dot(a, b):
    return sum(x*y for x, y in zip(a, b))


def _target(p):
    return [x+n*p["distance"] for x, n in zip(p["point"], p["normal"])]


def validate(spec):
    """Signed distance in mm along the outward normal. Require independent volumes."""
    if type(spec) is not dict or set(spec) != {"point", "normal", "distance", "before_mm3", "after_mm3"}:
        raise ValueError("invalid plane offset fields")
    p = dict(point=solid_ops.vector(spec["point"]), normal=solid_ops.axis(spec["normal"]),
             distance=float(solid_ops.scalar(spec["distance"])))
    if abs(p["distance"]) < .01:
        raise ValueError("plane offset too small")
    solid_ops.vector(_target(p))
    for key in ("before_mm3", "after_mm3"):
        v = spec[key]
        if type(v) not in (int, float) or not 0 < v <= 1e16:
            raise ValueError("expected finite positive volumes")
        p[key] = float(v)
    if (p["after_mm3"]-p["before_mm3"])*p["distance"] <= 0:
        raise ValueError("volume change inconsistent with requested direction")
    return p


def _copy(path):
    home = Path(os.environ.get("NXAK_JOB_HOME", str(Path.home())))
    jobs = home/".nxak-v2"/"jobs"
    if (not path.is_absolute() or path.parent.parent != jobs or path.name.lower() != "editing.prt"
            or not re.fullmatch("[0-9a-f]{32}", path.parent.name)):
        raise ValueError("isolated editing.prt job copy required")
    record = path.lstat()
    if (not stat.S_ISREG(record.st_mode) or record.st_nlink != 1 or path.resolve(strict=True) != path
            or any(getattr(x.lstat(), "st_file_attributes", 0) & 0x400 for x in (path, *path.parents))):
        raise ValueError("linked or redirected editing copy")


def _context(nx, session):
    part, display = session.Parts.Work, session.Parts.Display
    if (not part or not display or part.Tag != display.Tag or part.ComponentAssembly.RootComponent
            or part.PartUnits != nx.BasePart.Units.Millimeters):
        raise ValueError("expected a standalone displayed metric part")
    _copy(Path(part.FullPath))
    bodies = list(part.Bodies)
    if len(bodies) != 1 or not bodies[0].IsSolidBody:
        raise ValueError("expected a single solid")
    return part, bodies[0], nx.UF.UFSession.GetUFSession()


def _select(m, body, point, normal):
    matches = []
    for face in body.GetFaces():
        data = m.AskFaceData(face.Tag)
        if data[0] != 22 or m.AskPointContainment(point, face.Tag) != 1:
            continue
        # Plane direction from UF is already oriented, including on a cut face.
        if (_dot(data[2], normal) < 1-1e-10
                or abs(_dot(data[1], normal)-_dot(point, normal)) > .0001):
            continue
        matches.append((face, _dot(data[1], normal)))
    if len(matches) != 1:
        raise ValueError("expected a unique interior point on the requested oriented plane")
    for offset, state in ((-.002, 1), (0., 3), (.002, 2)):
        probe = [x+offset*n for x, n in zip(point, normal)]
        if m.AskPointContainment(probe, body.Tag) != state:
            raise ValueError("face normal or material side mismatch")
    return matches[0]


def _create(nx, part, face, distance):
    builder = part.Features.CreateOffsetFaceBuilder(nx.Features.Feature.Null)
    try:
        rule = part.ScRuleFactory.CreateRuleFaceDumb([face])
        builder.FaceCollector.ReplaceRules([rule], False)
        if [f.Tag for f in builder.FaceCollector.GetObjects()] != [face.Tag]:
            raise ValueError("offset target changed")
        builder.Direction = distance < 0
        builder.Distance.RightHandSide = solid_ops.length(abs(distance))
        feature = builder.CommitFeature()
        if not feature or feature.FeatureType != "OFFSET":
            raise RuntimeError("native offset did not commit")
        return feature.Tag
    finally:
        builder.Destroy()


def _verify(nx, session, p, created=None):
    part, body, uf = _context(nx, session)
    active = [ft for ft in part.Features if ft.FeatureType == "OFFSET" and not ft.Suppressed]
    if not active or (created is not None and active[-1].Tag != created):
        raise ValueError("missing active face offset")
    ft = active[-1]
    face, plane = _select(uf.Modeling, body, _target(p), p["normal"])
    if [f.Tag for f in ft.GetFaces()] != [face.Tag]:
        raise ValueError("unexpected offset feature faces")
    builder = part.Features.CreateOffsetFaceBuilder(ft)
    try:
        if ([f.Tag for f in builder.FaceCollector.GetObjects()] != [face.Tag]
                or builder.Direction != (p["distance"] < 0)
                or not math.isclose(builder.Distance.Value, abs(p["distance"]), abs_tol=1e-7)):
            raise ValueError("native offset control mismatch")
    finally:
        builder.Destroy()
    actual = plane-_dot(p["point"], p["normal"])
    volume = solid_ops.measure(uf, body, precision=.99999999)["volume_mm3"]
    if (not math.isclose(actual, p["distance"], abs_tol=.0001)
            or not math.isclose(volume, p["after_mm3"], rel_tol=1e-6)
            or (volume-p["before_mm3"])*actual <= 0):
        raise ValueError("offset distance or resulting volume mismatch")
    return dict(verified=True, native_type="OFFSET", point=_target(p), normal=p["normal"],
                distance_mm=actual, volume_mm3=volume, after_mm3=volume)


def verify(nx, session, spec):
    """Recheck resulting plane, native control and final volume on a reopened copy."""
    return _verify(nx, session, validate(spec))


def apply(nx, session, spec):
    """Check both measured volumes. Roll back on failed NX commit or postcondition."""
    p = validate(spec)
    part, body, uf = _context(nx, session)
    face, plane = _select(uf.Modeling, body, p["point"], p["normal"])
    before = solid_ops.measure(uf, body, precision=.99999999)["volume_mm3"]
    if not math.isclose(before, p["before_mm3"], rel_tol=1e-6):
        raise ValueError("source volume mismatch")
    mark = session.SetUndoMark(nx.Session.MarkVisibility.Invisible, "NXAK offset copy")
    try:
        tag = _create(nx, part, face, p["distance"])
        if not session.Parts.Work or session.Parts.Work.Tag != part.Tag:
            raise RuntimeError("work part changed")
        report = _verify(nx, session, p, tag)
        delta = report["after_mm3"]-before
        actual = report["distance_mm"]+_dot(p["point"], p["normal"])-plane
        if (not math.isclose(delta, p["after_mm3"]-p["before_mm3"], rel_tol=1e-6, abs_tol=1e-6)
                or not math.isclose(actual, p["distance"], abs_tol=.0001)):
            raise ValueError("measured plane or volume change mismatch")
        report.update(before_mm3=before, volume_change_mm3=delta, distance_mm=actual)
    except Exception:
        session.UndoToMark(mark, None)
        session.DeleteUndoMark(mark, None)
        raise
    session.DeleteUndoMark(mark, None)
    return report
