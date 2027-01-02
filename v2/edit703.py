"""Strict, numeric NX edits on a new copy. Shared by CPython and NX Python 3.7."""
import hashlib
import math
import re

KINDS = ("native_hub", "native_shaft", "native_sketch", "native_bearing", "native_pattern", "native_nodes")


def validate(recipe, params):
    if type(params) is not dict or set(params) != {"source_task_id", "source_sha256", "kind", "base", "changes"}:
        raise ValueError("expected source_task_id/source_sha256/kind/base/changes")
    for field, length in (("source_task_id", 32), ("source_sha256", 64)):
        value = params[field]
        if type(value) is not str or len(value) != length or not re.fullmatch("[0-9a-f]+", value):
            raise ValueError("invalid source reference")
    kind, base, changes = params["kind"], params["base"], params["changes"]
    if kind not in KINDS or type(base) is not dict or type(changes) is not dict or not changes:
        raise ValueError("expected supported native dimensions")
    if not changes.keys() <= base.keys() or any(type(v) not in (int, float) for v in changes.values()):
        raise ValueError("edit numeric inputs only")
    final = dict(base, **changes)
    if base == final:
        raise ValueError("no dimensions changed")
    for values in (base, final):
        recipe({"shape": kind, "params": values})
    return kind, final


def direct_module(field):
    if field == "heal":
        import delete_face776
        return delete_face776
    if field == "offset":
        import direct_edit776
        return direct_edit776
    raise ValueError("unsupported copy operation")


def direct_spec(params, field):
    if type(params) is not dict or set(params) != {"source_task_id", "source_sha256", field}:
        raise ValueError("expected a pinned source and one copy operation")
    for key, size in (("source_task_id", 32), ("source_sha256", 64)):
        value = params[key]
        if type(value) is not str or len(value) != size or not re.fullmatch("[a-f0-9]+", value):
            raise ValueError("invalid source identity")
    return direct_module(field).validate(params[field])


def direct_original(bg, params):
    p = direct_spec(params, "heal" if "heal" in params else "offset")
    key = params["source_task_id"]
    source = bg.status(key, True)
    if (source.get("artifact_integrity") != "matched" or source.get("shape") in ("surface_patch","surface_trim","surface_thicken")
            or source.get("artifact_sha256") != params["source_sha256"]):
        raise ValueError("expected verified solid source")
    if source.get("volume_mm3") is not None and not math.isclose(
            p["before_mm3"], source["volume_mm3"], rel_tol=1e-6):
        raise ValueError("source volume does not match")
    return bg.folder(key) / ("block.prt" if source["shape"] == "box" else "model.prt")


def original(bg, params):
    kind, _ = validate(bg.shapes.recipe, params)
    key = params["source_task_id"]
    source = bg.status(key, True)
    if (source.get("artifact_integrity") != "matched" or
            source.get("artifact_sha256") != params["source_sha256"]):
        raise ValueError("require an unchanged successful source")
    pair = (source["shape"], source["dimensions_mm"])
    if pair[0] == "native_edit":
        pair = validate(bg.shapes.recipe, pair[1])
    if pair != (kind, params["base"]):
        raise ValueError("wrong source recipe or dimensions")
    return bg.folder(key) / "model.prt"


def check_part(nx, session, part, shapes, kind, p):
    if (part != session.Parts.Work or part != session.Parts.Display or
            part.PartUnits != nx.BasePart.Units.Millimeters or
            part.ComponentAssembly.RootComponent is not None):
        raise ValueError("expected a standalone metric part")
    body, = list(part.Bodies)
    if not body.IsSolidBody:
        raise ValueError("solid required")
    rows = {}
    for expr in part.Expressions:
        if expr.Name.startswith("nxak_"):
            row = {"mm": expr.NumberValue}
            if expr.Name in ("nxak_height", "nxak_mid", "nxak_reach", "nxak_left", "nxak_right", "nxak_back", "nxak_ycenter") and expr.Name[5:] not in p:
                row["formula"] = expr.RightHandSide
            rows[expr.Name] = row
    check_values(shapes, kind, p, rows)
    expected = shapes.recipe({"shape": kind, "params": p})[2]
    uf = nx.UF.UFSession.GetUFSession()
    reading = shapes.ops.measure(uf, body)
    if kind == "native_nodes":
        types = {f.FeatureType.replace(" ", "").replace("_", "").upper() for f in part.Features}
        if not {"MIRRORSET", "PATTERNFEATURE"} <= types:
            raise ValueError("expected native pattern and mirror features")
    if kind in ("native_pattern", "native_nodes"):
        shapes._load(kind[7:] + "703")._check_holes(nx, uf, body, p)
    if kind == "native_sketch":
        sketch, = list(part.Sketches)
        state, free = sketch.GetStatus()
        if state == nx.Sketch.Status.NotEvaluated and hasattr(sketch, "CalculateStatus"):
            sketch.Activate(nx.Sketch.ViewReorient.FalseValue)
            try:
                sketch.CalculateStatus()
                state, free = sketch.GetStatus()
            finally:
                sketch.Deactivate(nx.Sketch.ViewReorient.FalseValue, nx.Sketch.UpdateLevel.Model)
        if state != nx.Sketch.Status.WellConstrained or free != 0:
            raise ValueError("sketch is no longer fully constrained")
    if kind in ("native_sketch", "native_pattern", "native_nodes", "native_bearing"):
        height = p["foot"] + p["span"] if kind == "native_bearing" else p["height"]
        box = [0, 0, 0, p["length"], p["width"], height]
    elif kind == "native_shaft":
        r = p["d1"]/2
        box = [-r, -r, 0, r, r, p["l1"]+p["l2"]+p["l3"]]
    else:
        r = p["od"]/2
        box = [-r, -r, 0, r, r, p["plate"]+p["rise"]]
    if (len(reading["bounds_mm"]) != 6 or
            not all(math.isclose(a, b, abs_tol=.002) for a,b in zip(box, reading["bounds_mm"]))):
        raise ValueError("associative dimensions did not update")
    actual = reading["volume_mm3"]
    if not math.isclose(actual, expected, rel_tol=1e-6, abs_tol=min(.001, expected*1e-4)):
        raise ValueError("associative update volume mismatch")
    return actual


def check_values(shapes, kind, p, rows):
    if kind in ("native_hub", "native_shaft"):
        return shapes._load("native702").checked_expressions(kind, p, rows)
    if kind in ("native_bearing", "native_pattern", "native_nodes"):
        module = kind[7:] + "703"
        return shapes._load(module).checked_expressions(kind, p, rows)
    if kind not in KINDS or type(rows) is not dict or not rows:
        raise ValueError("unknown expression set")
    if rows.keys() != {"nxak_" + key for key in p}:
        raise ValueError("unexpected dimensions")
    for name, value in p.items():
        row = rows.get("nxak_" + name)
        if (type(row) is not dict or set(row) != {"mm"} or type(row["mm"]) not in (int, float)
                or not math.isclose(row["mm"], value, abs_tol=1e-6)):
            raise ValueError("unmatched native input " + name)
    return rows


def run(nx, session, path, shapes, data, phase, sha):
    params = data["params"]
    direct = {"face_offset":"offset", "heal_hole":"heal"}.get(data.get("shape"))
    if direct:
        direct_spec(params, direct)
    else:
        kind, final = validate(shapes.recipe, params)
    copy = path / "editing.prt"
    if (phase not in ("edit", "verify") or session.Parts.Work is not None
            or session.Parts.Display is not None or copy.resolve() != copy or copy.stat().st_nlink != 1):
        raise ValueError("isolated job required")
    digest = hashlib.sha256()
    with copy.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1048576), b""):
            digest.update(chunk)
    if digest.hexdigest() != sha or phase == "edit" and sha != params["source_sha256"]:
        raise ValueError("copy changed")
    part, status = session.Parts.OpenDisplay(str(copy))
    try:
        if status.NumberUnloadedParts or part.FullPath.lower() != str(copy).lower():
            raise ValueError("unexpected load")
    finally:
        status.Dispose()
    if direct:
        module = direct_module(direct)
        if phase == "verify":
            return module.verify(nx, session, params[direct])
        result = module.apply(nx, session, params[direct])
        _save(nx, part)
        return result
    if phase == "verify":
        return check_part(nx, session, part, shapes, kind, final)
    check_part(nx, session, part, shapes, kind, params["base"])
    expressions = {item.Name: item for item in part.Expressions}
    mark = session.SetUndoMark(nx.Session.MarkVisibility.Invisible, "NXAK edit copy")
    for key, value in params["changes"].items():
        expressions["nxak_" + key].RightHandSide = shapes.ops.length(value)
    if session.UpdateManager.DoUpdate(mark) != 0:
        raise RuntimeError("NX rejected the dimensions")
    actual = check_part(nx, session, part, shapes, kind, final)
    _save(nx, part)
    return actual


def _save(nx, part):
    save = part.Save(nx.BasePart.SaveComponents.FalseValue, nx.BasePart.CloseAfterSave.FalseValue)
    try:
        if save.NumberUnsavedParts:
            raise RuntimeError("copy save failed")
    finally:
        save.Dispose()
