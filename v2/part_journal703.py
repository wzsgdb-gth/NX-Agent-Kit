"""Fixed NX 3.7+ batch Journal. Only open one private, digest-bound PRT copy."""
import hashlib
import json
import math
import os
from pathlib import Path
import re
import stat
import traceback


def local(path, directory=False):
    if (not path.is_absolute() or str(path).startswith(("\\", "//"))
            or ":" in str(path)[len(path.drive):] or ".." in path.parts
            or any(s.endswith((" ", ".")) for s in path.parts[1:])):
        raise ValueError("absolute local path required")
    if os.name == "nt":
        import ctypes
        if ctypes.windll.kernel32.GetDriveTypeW(path.anchor) not in (2, 3, 6):
            raise ValueError("local disk required")
    for part in tuple(reversed(path.parents)) + (path,):
        info = part.lstat()
        if stat.S_ISLNK(info.st_mode) or getattr(info, "st_file_attributes", 0) & 1024:
            raise ValueError("redirected path")
        if directory or part != path:
            if not stat.S_ISDIR(info.st_mode):
                raise ValueError("not a directory")
        elif not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or not info.st_size:
            raise ValueError("expected one private file")
    if path.resolve(strict=True) != path:
        raise ValueError("redirected location")
    return path


def digest(path, target=None):
    state = hashlib.sha256()
    before = local(path).stat()
    with path.open("rb") as src:
        if not os.path.samestat(before, os.fstat(src.fileno())):
            raise ValueError("file changed")
        for data in iter(lambda: src.read(1048576), b""):
            state.update(data)
            if target is not None:
                target.write(data)
    after = local(path).stat()
    if (not os.path.samestat(before, after) or before.st_size != after.st_size
            or before.st_mtime_ns != after.st_mtime_ns):
        raise ValueError("file changed")
    return state.hexdigest()


def named(key):
    return (type(key) is str and 0 < len(key) <= 64 and key.isidentifier()
            and not re.fullmatch("[pP][0-9]+", key))


def validate(changes, expected):
    if type(changes) is not dict or not 1 <= len(changes) <= 32:
        raise ValueError("require 1..32 named changes")
    for key, value in changes.items():
        if (not named(key) or type(value) not in (int, float)
                or not -100000 <= value <= 100000 or value != float(format(value, ".6f"))):
            raise ValueError("expected named numeric dimensions, max 6 decimal places")
    if type(expected) not in (int, float) or not 0 < expected <= 1e17:
        raise ValueError("expected a positive design volume")


def editable(expr, mm):
    if (not named(expr.Name) or expr.Type != "Number" or expr.Units is None
            or expr.Units.Tag != mm.Tag or any(getattr(expr, k, None) is not False for k in (
                "IsNoEdit", "IsNoUpdate", "IsRightHandSideLockedFromEdit", "IsUserLocked",
                "IsGeometricExpression", "IsInterpartExpression", "IsMeasurementExpression"))):
        return False
    raw = expr.RightHandSide.strip()
    if len(raw) > 64 or not re.fullmatch(r"[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][+-]?[0-9]+)?", raw):
        return False
    return (expr.GetOwningFeature() is None and math.isfinite(expr.NumberValue)
            and math.isclose(float(raw), expr.NumberValue, rel_tol=1e-10, abs_tol=1e-9))


def measure(nx, session, part, path):
    if (part != session.Parts.Work or part != session.Parts.Display
            or Path(part.FullPath).resolve() != path
            or part.PartUnits != nx.BasePart.Units.Millimeters
            or part.ComponentAssembly.RootComponent is not None
            or part.Expressions.GetInterpartReferences() or part.GetInterpartParents()
            or len(list(session.Parts)) != 1):
        raise ValueError("standalone unlinked metric part required")
    bodies = list(part.Bodies)
    if len(bodies) != 1 or not bodies[0].IsSolidBody:
        raise ValueError("single solid required")
    for feature in part.Features:
        if "LINK" in feature.FeatureType.upper() or "WAVE" in feature.FeatureType.upper():
            raise ValueError("linked feature")
    handles, fixed = {}, {}
    mm = part.UnitCollection.GetBase("Length")
    for i, expr in enumerate(part.Expressions):
        if i >= 10000 or expr.IsInterpartExpression:
            raise ValueError("too many expressions or interpart dependency")
        if editable(expr, mm):
            if len(handles) >= 512 or expr.Name in handles:
                raise ValueError("too many or duplicate editable inputs")
            handles[expr.Name] = expr
        else:
            fixed[expr.Name] = expr.RightHandSide
    uf = nx.UF.UFSession.GetUFSession()
    body = bodies[0]
    values = uf.Modeling.AskMassProps3d([body.Tag], 1, 1, 3, 1., 1, [.99999]+[0.]*10)[0]
    vol = values[1] * 1000
    bounds = list(uf.ModlGeneral.AskBoundingBox(body.Tag))
    if not 0 < vol <= 1e17 or len(bounds) != 6 or not all(map(math.isfinite, bounds)):
        raise ValueError("invalid geometry")
    return handles, dict(editable_mm={k: v.NumberValue for k, v in handles.items()},
                         volume_mm3=vol, bounds_mm=bounds,
                         fixed_sha256=hashlib.sha256(json.dumps(fixed, sort_keys=True).encode()).hexdigest())


def check(record, changes, expected):
    if (not all(math.isclose(record["editable_mm"][key], value, abs_tol=1e-8)
                for key, value in changes.items())
            or not math.isclose(record["volume_mm3"], expected, rel_tol=1e-6,
                                abs_tol=min(.001, expected*1e-4))):
        raise ValueError("unexpected dimensions or volume")


def run(nx, session, path, phase, sha, changes, expected):
    if (phase not in ("inspect", "edit", "verify") or path.name != "input.prt"
            or session.Parts.Work is not None or session.Parts.Display is not None
            or digest(path) != sha):
        raise ValueError("fresh session and pinned input copy required")
    if phase != "inspect":
        validate(changes, expected)
    part, status = session.Parts.OpenDisplay(str(path))
    try:
        if status.NumberUnloadedParts:
            raise ValueError("incomplete part")
    finally:
        status.Dispose()
    handles, before = measure(nx, session, part, path)
    if phase == "inspect":
        return before
    if phase == "verify":
        check(before, changes, expected)
        return before
    if not changes.keys() <= handles.keys() or any(
            before["editable_mm"][k] == v for k, v in changes.items()):
        raise ValueError("unknown, protected or unchanged input")
    mark = session.SetUndoMark(nx.Session.MarkVisibility.Invisible, "NXAK isolated copy")
    for key, value in changes.items():
        handles[key].RightHandSide = format(value, ".6f").rstrip("0").rstrip(".")
    if session.UpdateManager.DoUpdate(mark) != 0:
        raise ValueError("update failed")
    _, after = measure(nx, session, part, path)
    check(after, dict(before["editable_mm"], **changes), expected)
    if (after["fixed_sha256"] != before["fixed_sha256"]
            or after["editable_mm"].keys() != before["editable_mm"].keys()
            or digest(path) != sha):
        raise ValueError("unrequested changes")
    saved = part.Save(nx.BasePart.SaveComponents.FalseValue, nx.BasePart.CloseAfterSave.FalseValue)
    try:
        if saved.NumberUnsavedParts:
            raise ValueError("save failed")
    finally:
        saved.Dispose()
    return after


def main():
    lab = local(Path(os.environ["NXAK_COPY_LAB"]), True)
    phase = os.environ["NXAK_COPY_PHASE"]
    if phase not in ("inspect", "edit", "verify"):
        raise ValueError("unknown phase")
    folder = local(lab / phase, True)
    if Path.cwd().resolve() != folder:
        raise ValueError("unexpected working directory")
    try:
        import NXOpen
        import NXOpen.UF
        changes, expected = json.loads(os.environ["NXAK_COPY_SPEC"])
        record = run(NXOpen, NXOpen.Session.GetSession(), lab / "input.prt", phase,
                     os.environ["NXAK_COPY_DIGEST"], changes, expected)
        with (folder / "receipt.json").open("x", encoding="utf8") as stream:
            json.dump(record, stream, allow_nan=False)
    except Exception:
        with (folder / "error.txt").open("x", encoding="utf8") as stream:
            traceback.print_exc(file=stream)
        raise


if __name__ == "__main__":
    main()
