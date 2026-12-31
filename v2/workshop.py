"""Fixed workshop operations for NX Python 3.7. Loaded by both Journals."""

import hashlib
import json
import math
import os
import re
import shutil
import stat
import time
import tempfile
from contextlib import contextmanager
from pathlib import Path

FIELDS = {
    "counterbore": "target x y bore depth outer recess offset",
    "countersink": "target x y bore depth outer angle offset",
    "shell": "target thickness index",
    "thicken": "target thickness reverse",
    "loft": "profiles body",
    "helix": "pitch diameter turns",
    "color": "target color",
    "face_color": "target faces color",
    "view": "orient",
    "param": "target values",
    "dimensions": "target values",
    "refresh": "sheet",
    "project": "sheet view x y",
    "sheet": "name size projection scale model_view",
    "radial": "target view index x y measurement expected",
    "dimension": "target view first second x y measurement",
    "export_step": "path",
    "import_step": "path digest",
    "import_bound": "path digest fit save_to",
}
VIEWS = {
    "iso": "Isometric",
    "front": "Front",
    "top": "Top",
    "bottom": "Bottom",
    "left": "Left",
    "right": "Right",
    "back": "Back",
}
SIZES = {"A4": (297.0, 210.0), "A3": (420.0, 297.0), "A2": (594.0, 420.0),
         "A1": (841.0, 594.0), "A0": (1189.0, 841.0)}
READS = (
    "nx_list_dimensions",
    "nx_list_drafting_views",
    "nx_expressions",
    "nx_sheet_bodies",
)
IDENT = re.compile(r"[A-Za-z_][A-Za-z0-9_]{0,47}")
DIGEST = re.compile("[a-f0-9]{64}")


def number(v, minimum=-100000, maximum=100000):
    if type(v) not in (float, int) or not minimum <= v <= maximum:
        raise ValueError("invalid numeric parameter")
    return v


def tag(value):
    if not isinstance(value, str) or not re.fullmatch("[1-9][0-9]{0,19}", value):
        raise ValueError("use a current decimal NX tag")
    return value


def step_path(name):
    if not isinstance(name, str) or not re.fullmatch(
        r"[a-zA-Z0-9_\-\u4e00-\u9fff]{1,64}\.(?:step|stp)", name, re.IGNORECASE
    ):
        raise ValueError("expected a simple STEP filename")
    if re.fullmatch(
        r"CON|NUL|AUX|PRN|COM[0-9]|LPT[0-9]", name.split(".")[0], re.IGNORECASE
    ):
        raise ValueError("reserved filename")
    root = Path.home() / ".nxak-v2" / "test-parts"
    path = root / name
    if (
        root.resolve() != root.absolute()
        or path.is_symlink()
        or path.resolve().parent != root
    ):
        raise ValueError("redirected path")
    if path.exists() and (not path.is_file() or path.stat().st_nlink != 1):
        raise ValueError("expected ordinary unshared file")
    return path


def _stamp(info):
    if (not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or
            getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT):
        raise ValueError("expected a regular unshared file")
    return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns


def _read_file(path, step=False, verified=None):
    before = _stamp(path.lstat())
    if step and not 1 <= before[2] <= 128 * 1024 * 1024:
        raise ValueError("STEP file outside test size limit")
    h = hashlib.sha256()
    with path.open("rb") as stream:
        if _stamp(os.fstat(stream.fileno())) != before:
            raise ValueError("file changed before reading")

        def chunks():
            remaining = before[2]
            while remaining:
                data = stream.read(min(65536, remaining))
                if not data:
                    raise ValueError("file truncated")
                h.update(data)
                remaining -= len(data)
                yield data

        if step and before != verified:
            _step_envelope(chunks())
        else:
            for _ in chunks():
                pass
        if stream.read(1) or _stamp(os.fstat(stream.fileno())) != before:
            raise ValueError("file changed during reading")
    if _stamp(path.lstat()) != before:
        raise ValueError("file replaced during reading")
    return before, h.hexdigest()


def _step_records(chunks):
    # Preserve lexical state across reads. Ignore terminators within comments,
    # quoted strings (including adjacent doubled quotes), and binary literals.
    tokens = re.compile(br"""[;/*'"]|\s+|[^;/*'"\s]+""")
    quote = None
    comment = star = slash = gap = False
    word = b""
    for chunk in chunks:
        for match in tokens.finditer(chunk):
            token = match.group()
            if comment:
                if star and token == b"/":
                    comment = False
                star = token == b"*"
                continue
            if quote:
                if quote == token:
                    quote = None
                continue
            if slash:
                slash = False
                if token == b"*":
                    comment, star, gap = True, False, True
                    continue
                word = b"?"
            if token == b"/":
                slash = True
            elif token in (b"'", b'"'):
                quote, word = token, b"?"
            elif token == b";":
                yield word
                word, gap = b"", False
            elif token.isspace():
                gap = True
            else:
                # Keep only enough bytes to identify complete section records.
                if (gap and word) or len(word) + len(token) > 20:
                    word = b"?"
                else:
                    word += token
                gap = False
    if quote or comment or slash or word:
        raise ValueError("unfinished STEP record")


def _step_envelope(chunks):
    # Check the AP214 exchange envelope, not individual entities or geometry.
    expected = (b"ISO-10303-21", b"HEADER", b"ENDSEC", b"DATA", b"ENDSEC", b"END-ISO-10303-21")
    index = 0
    for record in _step_records(chunks):
        if index < len(expected) and record == expected[index]:
            index += 1
        elif index == 5 and record == b"DATA":
            index = 4
        elif not record or index not in (2, 4) or record in expected:
            raise ValueError("unexpected STEP section")
    if index != len(expected):
        raise ValueError("incomplete STEP file")


def step_digest(path):
    return _read_file(path, step=True)[1]


def _stable_step(path, timeout=5.0):
    started = time.monotonic()
    deadline = started + timeout
    previous = None
    while time.monotonic() < deadline:
        try:
            # Large files need extra scanning time. Never reset the start time.
            size = path.lstat().st_size
            deadline = max(deadline, started + min(30.0, timeout + size / (5 * 1024 * 1024)))
            # Rehash the entire second sample. A matching digest reuses the first
            # sample's parsed envelope. A changed digest needs a fresh parse.
            known = previous[0] if previous else None
            current = _read_file(path, step=True, verified=known)
            if known == current[0] and current != previous:
                current = _read_file(path, step=True)
        except (OSError, ValueError):
            current = None
        if current is not None and current == previous and time.monotonic() < deadline:
            return current
        previous = current
        time.sleep(0.25)
    raise ValueError("STEP completion not confirmed; inspect before retrying")


def is_modified(nx, part):
    try:
        value = part.IsModified
    except AttributeError:
        value = nx.UF.UFSession.GetUFSession().Part.IsModified(part.Tag)
    if type(value) not in (bool, int) or value not in (0, 1):
        raise ValueError("unknown part modification state")
    return bool(value)


def _export_source(nx, session, directory):
    part = session.Parts.Work
    if not part or part.Tag != session.Parts.Display.Tag or is_modified(nx, part) or not part.FullPath:
        raise ValueError("expected the saved displayed work part")
    source = Path(part.FullPath)
    if source.parent != directory or source.suffix.lower() != ".prt" or source.resolve() != source:
        raise ValueError("unexpected export source")
    return part.Tag, str(source), _read_file(source)


def recess(p):
    if "angle" in p:
        return (p["outer"] - p["bore"]) / (2 * math.tan(math.radians(p["angle"] / 2)))
    return p["recess"]


def validate(job):
    if set(job) != {"op", "kind", "params", "snapshot"} or job["op"] != "workshop":
        raise ValueError("unknown job structure")
    k, p = job["kind"], job["params"]
    if k not in FIELDS or not isinstance(p, dict) or set(p) != set(FIELDS[k].split()):
        raise ValueError("unexpected operation or arguments")
    if "target" in p or k in ("export_step", "refresh", "project"):
        if not isinstance(job["snapshot"], str) or not DIGEST.fullmatch(
            job["snapshot"]
        ):
            raise ValueError("fresh snapshot required")
    elif job["snapshot"] is not None:
        raise ValueError("unexpected selection")
    for key, v in p.items():
        if key in ("target", "view", "sheet"):
            tag(v)
        elif key in ("x", "y"):
            number(v)
        elif key in (
            "bore",
            "outer",
            "depth",
            "pitch",
            "diameter",
            "thickness",
            "recess",
        ):
            number(v, 0.01)
            if k == "shell" and key == "thickness" and v <= 0.01:
                raise ValueError("wall must exceed 0.01 mm")
        elif key in ("first", "second", "index"):
            if type(v) is not int or not 0 <= v < 80:
                raise ValueError("invalid zero-based index")
        elif key == "color":
            if type(v) is not int or not 1 <= v <= 216:
                raise ValueError("palette must be 1..216")
        elif key == "faces":
            if (
                not isinstance(v, list)
                or not 1 <= len(v) <= 32
                or len(set(map(tag, v))) != len(v)
            ):
                raise ValueError("select distinct face tags")
        elif key == "path":
            step_path(v)
    if k in ("counterbore", "countersink"):
        number(p["offset"], 0)
        if k == "countersink":
            number(p["angle"], 1, 179)
        if p["outer"] <= p["bore"] or not 0.01 <= recess(p) < p["depth"]:
            raise ValueError("invalid recess for this bore and depth")
    elif k == "loft":
        rows = p["profiles"]
        if (
            p["body"] not in ("solid", "sheet")
            or not isinstance(rows, list)
            or not 2 <= len(rows) <= 12
        ):
            raise ValueError("expected 2..12 circular sections")
        last = None
        for row in rows:
            if not isinstance(row, dict) or set(row) != {"x", "y", "z", "r"}:
                raise ValueError("expected circle x,y,z,r")
            for a in "xyz":
                number(row[a])
            number(row["r"], 0.01)
            if last is not None and row["z"] - last < 0.01:
                raise ValueError("sections must ascend along Z")
            last = row["z"]
    elif k == "thicken" and type(p["reverse"]) is not bool:
        raise TypeError("expected direction flag")
    elif k == "helix":
        if number(p["turns"], 0.01, 500) * p["pitch"] > 100000:
            raise ValueError("helix too long")
    elif k == "dimensions":
        validate_dimensions(p)
    elif k == "param":
        values = p["values"]
        if not isinstance(values, dict) or not 1 <= len(values) <= 8:
            raise ValueError("expected 1..8 named expressions")
        for name, value in values.items():
            if not IDENT.fullmatch(name):
                raise ValueError("invalid expression name")
            number(value)
    elif k == "view" and p["orient"] not in (*VIEWS, "fit"):
        raise ValueError("unknown orientation")
    elif k == "sheet":
        if (
            not IDENT.fullmatch(p["name"])
            or p["size"] not in SIZES
            or p["projection"] not in ("first", "third")
            or p["model_view"] not in VIEWS.values()
        ):
            raise ValueError("invalid drawing settings")
        number(p["scale"], 0.01, 100)
    elif k == "radial":
        number(p["expected"], 0.01)
        if p["measurement"] not in ("radius", "diameter"):
            raise ValueError("invalid radial measurement")
    elif k == "dimension":
        if p["first"] == p["second"] or p["measurement"] not in (
            "horizontal",
            "vertical",
        ):
            raise ValueError("choose two distinct edges and horizontal or vertical")
    elif k in ("import_step", "import_bound"):
        if type(p["digest"]) is not str or not DIGEST.fullmatch(p["digest"]):
            raise ValueError("invalid fingerprint")
        if k == "import_bound" and (type(p["fit"]) is not bool or
                (p["save_to"] is not None and type(p["save_to"]) is not str)):
            raise ValueError("invalid import settings")


def find(items, key):
    for item in items:
        if str(item.Tag) == key:
            return item
    raise ValueError("object not found in work part")


def stamp(obj):
    return hashlib.sha256(
        json.dumps(obj, sort_keys=True, allow_nan=False).encode()
    ).hexdigest()


def expressions(items):
    rows = []
    for i, expr in enumerate(items):
        if i >= 100:
            raise ValueError("expression list exceeds test limit")
        rhs = str(expr.RightHandSide)
        rows.append(
            {
                "name": str(expr.Name)[:48],
                "formula": rhs[:100],
                "editable": bool(
                    len(rhs) <= 100
                    and IDENT.fullmatch(expr.Name)
                    and re.fullmatch(
                        r"[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)", rhs.strip()
                    )
                ),
            }
        )
    if len(json.dumps(rows, ensure_ascii=False).encode("utf8")) > 30000:
        raise ValueError("expression payload exceeds transport limit")
    return rows


def _dimension_number(value):
    number(value, 0.01, 100000)
    if float(format(value, ".6f")) != value:
        raise ValueError("use at most six decimal places in mm")
    return float(value)


def validate_dimensions(params):
    if not isinstance(params, dict) or set(params) != {"target", "values"}:
        raise ValueError("expected a cylinder and dimension changes")
    tag(params["target"])
    values = params["values"]
    if not isinstance(values, dict) or not values or set(values) - {"d", "h"}:
        raise ValueError("choose d and/or h, never an expression name")
    for value in values.values():
        _dimension_number(value)


def _dimension_refs(items):
    if not isinstance(items, (list, tuple)):
        items = (items,)
    return [item for item in items if item is not None]


def _dimension_expression(expr, key):
    if any(getattr(expr, field, None) is not False for field in (
        "IsNoEdit", "IsNoUpdate", "IsRightHandSideLockedFromEdit",
        "IsInterpartExpression", "IsMeasurementExpression",
    )):
        raise ValueError("cannot verify an unlocked local expression")
    owners = _dimension_refs(expr.GetOwningFeature())
    if (getattr(expr, "IsUserLocked", False)
            or [str(f.Tag) for f in owners] != [key]
            or any(str(f.Tag) != key for f in _dimension_refs(expr.GetUsingFeatures()))
            or _dimension_refs(expr.GetReferencingExpressions())):
        raise ValueError("shared or foreign expression")
    unit = expr.Units
    if unit is None or str(unit.Name).lower() not in ("millimeter", "millimetre", "mm"):
        raise ValueError("only millimeter expressions are supported")
    rhs = expr.RightHandSide
    if (not isinstance(rhs, str) or len(rhs) > 100
            or not re.fullmatch(r"\+?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)", rhs.strip())):
        raise ValueError("only literal dimensions may be edited")
    value = _dimension_number(float(rhs))
    if not math.isclose(number(expr.Value), value, rel_tol=0, abs_tol=1e-9):
        raise ValueError("dimension value and literal differ")
    return value


def _cylinder_geometry(measured, values, origin, direction):
    d, h = values["d"], values["h"]
    volume = math.pi * d * d * h / 4
    area = math.pi * d * (h + d / 2)
    # The extremum in each coordinate is a cap centre plus the projection
    # of its radius onto that coordinate. Check position as well as size.
    lower, upper = [], []
    for start, component in zip(origin, direction):
        end = start + h * component
        extent = d * math.sqrt(max(0.0, 1 - component * component)) / 2
        lower.append(min(start, end) - extent)
        upper.append(max(start, end) + extent)
    bounds = measured["bounds_mm"]
    if (measured["face_count"] != 3 or len(bounds) != 6
            or not math.isclose(measured["volume_mm3"], volume, rel_tol=1e-7, abs_tol=1e-8)
            or not math.isclose(measured["area_mm2"], area, rel_tol=1e-7, abs_tol=1e-8)
            or any(not math.isclose(a, b, rel_tol=0, abs_tol=1e-5)
                   for a, b in zip(bounds, lower + upper))):
        raise ValueError("measured solid does not match the simple cylinder")


def _dimension_state(ops, nx, session, key):
    part = session.Parts.Work
    if (part is None or session.Parts.Display is None
            or part.Tag != session.Parts.Display.Tag
            or part.PartUnits != nx.BasePart.Units.Millimeters):
        raise ValueError("display the metric work part")
    feature = find(part.Features, tag(key))
    if (str(feature.FeatureType).upper() != "CYLINDER" or feature.Suppressed
            or _dimension_refs(feature.GetAllChildren())
            or _dimension_refs(feature.GetParents())
            or any(feature.GetFeatureErrorMessages() or ())
            or any(feature.GetFeatureWarningMessages() or ())):
        raise ValueError("select a healthy independent cylinder feature")
    owned = [b for b in feature.GetBodies() if b is not None]
    if (len(owned) != 1 or not owned[0].IsSolidBody
            or [str(f.Tag) for f in owned[0].GetFeatures() if f is not None] != [key]):
        raise ValueError("expected a cylinder that alone defines one solid")
    body_id = tag(str(owned[0].Tag))
    bodies = ops.bodies(part)
    if body_id not in bodies or len(bodies) != len(list(part.Bodies)):
        raise ValueError("expected only work-part solids")

    # GetExpressions has no stable order. Only bind to persistent expressions
    # owned by this feature, not a builder copy or a similarly named parameter.
    expressions = [e for e in feature.GetExpressions() if e is not None]
    by_tag = {tag(str(e.Tag)): e for e in expressions}
    if (not 2 <= len(expressions) <= 100 or len(by_tag) != len(expressions)
            or len({e.Name for e in expressions}) != len(expressions)):
        raise ValueError("ambiguous feature expressions")
    with managed(part.Features.CreateCylinderBuilder(feature)) as builder:
        if (builder.Type != nx.Features.CylinderBuilder.Types.AxisDiameterAndHeight
                or builder.ReverseDirection):
            raise ValueError("expected a forward axis, diameter and height cylinder")
        operation = builder.BooleanOption.Type
        if operation != nx.GeometricUtilities.BooleanOperation.BooleanType.Create:
            raise ValueError("boolean cylinders are not supported")
        pt, vec = builder.Origin, builder.Direction
        origin = ops.vector([pt.X, pt.Y, pt.Z])
        direction = ops.axis([vec.X, vec.Y, vec.Z])
        mapped = {}
        for alias, expr in (("d", builder.Diameter), ("h", builder.Height)):
            actual = by_tag.get(str(expr.Tag))
            if (actual is None or actual.Name != expr.Name
                    or not IDENT.fullmatch(actual.Name)):
                raise ValueError("builder expression not uniquely bound to feature")
            mapped[alias] = actual
        if mapped["d"].Tag == mapped["h"].Tag:
            raise ValueError("diameter and height share one expression")

    values = {k: _dimension_expression(e, key) for k, e in mapped.items()}
    uf = nx.UF.UFSession.GetUFSession()
    target = ops.measure(uf, bodies.pop(body_id))
    _cylinder_geometry(target, values, origin, direction)
    other = ops.snapshot(part, uf, bodies)
    names = {k: e.Name for k, e in mapped.items()}
    identity = [os.getpid(), str(part.Tag), key, body_id, origin, direction, other,
                {k: (str(e.Tag), e.Name, str(e.Units.Name)) for k, e in mapped.items()}]
    formulas = sorted((s, e.Name, e.RightHandSide) for s, e in by_tag.items())
    # Repeated NX 1872 UF mass queries can differ by ~1e-13.
    # Use the native rounded geometry stamp instead of raw floating values.
    geometry = ops.snapshot(part, uf, {body_id: owned[0]}, {body_id: target})
    digest = stamp([identity, values, formulas, geometry])
    report = dict(feature=key, values=values, snapshot=digest, body_id=body_id, expressions=names)
    return report, mapped, identity, target


def dimensions(ops, nx, session, key):
    """Read verified d/h in millimeters for an independent cylinder."""
    return _dimension_state(ops, nx, session, key)[0]


def update_dimensions(ops, nx, session, job, mark):
    """Run under task_journal's reviewed undo mark. Any failed check must propagate."""
    if (set(job) != {"op", "kind", "params", "snapshot"}
            or job["op"] != "workshop" or job["kind"] != "dimensions"):
        raise ValueError("invalid dimension job")
    params = job["params"]
    validate_dimensions(params)
    key = params["target"]
    before, expressions, identity, measured = _dimension_state(ops, nx, session, key)
    if before["snapshot"] != job["snapshot"]:
        raise ValueError("cylinder selection changed")
    wanted = dict(before["values"], **params["values"])
    if wanted == before["values"]:
        raise ValueError("no cylinder dimension would change")
    for alias, value in params["values"].items():
        if value != before["values"][alias]:
            expressions[alias].RightHandSide = format(value, ".6f")
    if session.UpdateManager.DoUpdate(mark) != 0:
        raise RuntimeError("NX cylinder update returned errors")
    after, _, current, result = _dimension_state(ops, nx, session, key)
    if current != identity:
        raise RuntimeError("cylinder binding, placement or another solid changed")
    if after["values"] != wanted or all(
        measured[field] == result[field] for field in ("bounds_mm", "area_mm2", "volume_mm3")
    ):
        raise RuntimeError("cylinder update not confirmed by geometry and expression readback")


def feature_data(part, key):
    feature = find(part.Features, tag(key))
    data = expressions(feature.GetExpressions())
    return {
        "feature": key,
        "values": data,
        "snapshot": stamp([os.getpid(), str(part.Tag), key, data]),
    }


def sheets(part):
    return [b for b in part.Bodies if not b.IsSolidBody and b.IsSheetBody]


def sheet_data(part):
    rows = [
        {"id": str(b.Tag), "faces": [str(f.Tag) for f in b.GetFaces()]}
        for b in sheets(part)
    ]
    if len(rows) > 32 or sum(len(r["faces"]) for r in rows) > 500:
        raise ValueError("too many sheets or faces")
    return {"sheets": rows, "snapshot": stamp([os.getpid(), str(part.Tag), rows])}


def drawing_views(part):
    return list(part.DrawingSheets.CurrentDrawingSheet.GetDraftingViews())


def view_state(part):
    sheet = part.DrawingSheets.CurrentDrawingSheet
    if sheet is None:
        raise ValueError("open a drawing sheet first")
    views = drawing_views(part)
    sheet_id = str(sheet.Tag)
    digest = stamp(
        [os.getpid(), str(part.Tag), sheet_id, sorted(str(v.Tag) for v in views)]
    )
    return sheet_id, views, digest


def read(ops, nx, session, method):
    part = session.Parts.Work
    if (
        part is None
        or part.Tag != session.Parts.Display.Tag
        or part.PartUnits != nx.BasePart.Units.Millimeters
    ):
        raise ValueError("select a displayed metric part")
    if method.startswith("nx_dimensions:"):
        return dimensions(ops, nx, session, method.split(":", 1)[1])
    if method.startswith("nx_params:"):
        return feature_data(part, method.split(":", 1)[1])
    if method == "nx_expression_values":
        rows = []
        for expr in part.Expressions.GetVisibleExpressions():
            if len(rows) >= 100:
                raise ValueError("expression list exceeds test limit")
            try:
                value = expr.Value
            except (AttributeError, nx.NXException):
                value = None
            if type(value) not in (float, int) or not math.isfinite(value):
                value = None
            units = getattr(expr, "Units", None)
            unit = str(units.Name) if units is not None else None
            rows.append(dict(name=str(expr.Name), value=value, unit=unit,
                             formula=str(expr.RightHandSide)[:100]))
        if len(json.dumps(rows).encode("utf8")) > 30000:
            raise ValueError("expression list too large")
        return {"expressions": rows}
    if method == "nx_expressions":
        return {"expressions": expressions(part.Expressions.GetVisibleExpressions())}
    if method == "nx_sheet_bodies":
        return sheet_data(part)
    if method == "nx_list_drafting_views":
        if part.DrawingSheets.CurrentDrawingSheet is None:
            return dict(views=[], partial=False, sheet_id=None, snapshot=None,
                        no_active_sheet=True)
        sheet_id, views, digest = view_state(part)
        return {
            "sheet_id": sheet_id,
            "snapshot": digest,
            "views": [{"id": str(v.Tag), "name": str(v.Name)[:48]} for v in views[:50]],
            "partial": len(views) > 50,
        }
    if method == "nx_list_dimensions":
        dims = list(part.Dimensions)
        return {
            "dimensions": [
                {
                    "id": str(d.Tag),
                    "value": float(d.ComputedSize),
                    "name": str(d.Name)[:48],
                }
                for d in dims[:50]
            ],
            "partial": len(dims) > 50,
        }
    if not method.startswith("nx_list_faces:"):
        raise ValueError("unsupported read operation")
    key = tag(method.split(":", 1)[1])
    selected = ops.bodies(part)
    faces = list(selected[key].GetFaces())
    return {
        "body_id": key,
        "faces": [
            {
                "index": i,
                "tag": str(f.Tag),
                "type": str(f.SolidFaceType)[:40],
                "color": int(f.Color),
                "edges": len(f.GetEdges()),
            }
            for i, f in enumerate(faces[:80])
        ],
        "partial": len(faces) > 80,
        "snapshot": ops.snapshot(
            part, nx.UF.UFSession.GetUFSession(), selected, captured_faces={key: faces}
        ),
    }


def check(ops, nx, session, job):
    validate(job)
    k, p = job["kind"], job["params"]
    part = session.Parts.Work
    if (
        part is None
        or part.Tag != session.Parts.Display.Tag
        or part.PartUnits != nx.BasePart.Units.Millimeters
    ):
        raise ValueError("select a displayed metric part")
    state = None
    if k in ("refresh", "project"):
        sheet_id, views, state = view_state(part)
        if p["sheet"] != sheet_id or not 1 <= len(views) <= 50:
            raise ValueError("select current sheet with 1..50 views")
        if k == "project":
            find(views, p["view"])
            sheet = part.DrawingSheets.CurrentDrawingSheet
            if len(views) >= 50 or not (
                0 < p["x"] < sheet.Length and 0 < p["y"] < sheet.Height
            ):
                raise ValueError(
                    "place the view inside a sheet with fewer than 50 views"
                )
    elif k == "dimensions":
        report = dimensions(ops, nx, session, p["target"])
        if all(report["values"][key] == value for key, value in p["values"].items()):
            raise ValueError("no cylinder dimension changed")
        state = report["snapshot"]
    elif k == "param":
        report = feature_data(part, p["target"])
        state = report["snapshot"]
        if not set(p["values"]) <= {
            row["name"] for row in report["values"] if row["editable"]
        }:
            raise ValueError("only literal feature expressions may change")
    elif k == "thicken":
        state = sheet_data(part)["snapshot"]
        find(sheets(part), p["target"])
    elif k in ("import_step", "import_bound"):
        if any(True for _ in part.Bodies):
            raise ValueError("use an empty metric test part")
        if step_digest(step_path(p["path"])) != p["digest"]:
            raise ValueError("STEP file changed")
        _import_settings(session.DexManager, step_path(p["path"]))
    elif "target" in p or k == "export_step":
        selected = ops.bodies(part)
        state = ops.snapshot(part, nx.UF.UFSession.GetUFSession(), selected)
        if k == "export_step":
            source = Path(part.FullPath)
            if (
                source.parent != step_path(p["path"]).parent
                or source.suffix.lower() != ".prt"
                or not source.is_file()
                or source.is_symlink()
                or source.stat().st_nlink != 1
            ):
                raise ValueError("export only a saved test part in test-parts")
            if (
                not selected
                or step_path(p["path"]).exists()
                or not part.FullPath
                or is_modified(nx, part)
            ):
                raise ValueError("save work part first and choose a new filename")
        else:
            body = selected[p["target"]]
            if k == "shell" and p["index"] >= len(body.GetFaces()):
                raise ValueError("missing face")
            if k == "face_color" and not set(p["faces"]) <= {
                str(f.Tag) for f in body.GetFaces()
            }:
                raise ValueError("face not on target")
            if k == "radial":
                find(drawing_views(part), p["view"])
                edges = list(body.GetEdges())
                if (
                    p["index"] >= len(edges)
                    or edges[p["index"]].SolidEdgeType != nx.Edge.EdgeType.Circular
                ):
                    raise ValueError("choose a circular edge on the selected body")
            if k == "dimension":
                find(drawing_views(part), p["view"])
                if max(p["first"], p["second"]) >= len(body.GetEdges()):
                    raise ValueError("missing edge")
    if state != job["snapshot"]:
        raise ValueError("stale selection")
    if k == "export_step":
        return state, _export_source(nx, session, step_path(p["path"]).parent)
    return part.Tag, state


@contextmanager
def managed(builder):
    try:
        yield builder
    finally:
        builder.Destroy()


def cut(ops, nx, part, p):
    uf = nx.UF.UFSession.GetUFSession()
    body = ops.bodies(part)[p["target"]]
    data = ops.measure(uf, body)
    z = data["bounds_mm"][5] - p["offset"]
    depth = recess(p)
    wide = {"d": p["outer"]} if "recess" in p else {"d1": p["outer"], "d2": p["bore"]}
    for tool, h in ((wide, depth), ({"d": p["bore"]}, p["depth"])):
        before = ops.bodies(part)
        prior = ops.measure(uf, body)["volume_mm3"]
        tool.update({"h": h, "dir": [0, 0, -1], "origin": [p["x"], p["y"], z]})
        ops.create(nx, part, "cone" if "d1" in tool else "cylinder", tool)
        plus = ops.bodies(part)
        if not before.keys() < plus.keys() or len(plus) != len(before) + 1:
            raise RuntimeError("missing cutter")
        cutter = plus[next(iter(plus.keys() - before.keys()))]
        others = set(before) - {str(body.Tag)}
        ops.combine(nx, part, body, cutter, "subtract")
        after = ops.bodies(part)
        if not others < after.keys() or len(after) != len(before):
            raise RuntimeError("cut must leave one target")
        body = after[next(iter(after.keys() - others))]
        if not 0 < ops.measure(uf, body)["volume_mm3"] < prior:
            raise RuntimeError("cut did not reduce volume")


def _shell_planes(bounds):
    corners = [
        (x, y, z)
        for x in (bounds[0], bounds[3])
        for y in (bounds[1], bounds[4])
        for z in (bounds[2], bounds[5])
    ]
    return [
        frozenset(point for point in corners if point[i % 3] == value)
        for i, value in enumerate(bounds)
    ]


def _shell_faces(nx, faces):
    result = []
    for face in faces:
        edges = list(face.GetEdges())
        if face.SolidFaceType != nx.Face.FaceType.Planar or len(edges) not in (4, 8):
            raise ValueError("shell requires planar rectangular faces")
        points = set()
        for edge in edges:
            if edge.SolidEdgeType != nx.Edge.EdgeType.Linear:
                raise ValueError("shell requires straight edges")
            for v in edge.GetVertices():
                points.add(tuple(round(n, 5) for n in (v.X, v.Y, v.Z)))
        if len(points) != len(edges):
            raise ValueError("unexpected shell face topology")
        result.append(frozenset(points))
    return result


def _shell_expected(nx, faces, initial, p):
    if len(faces) != 6 or initial["edge_count"] != 12:
        raise ValueError("shell requires an axis-aligned box")
    bounds = [round(n, 5) for n in initial["bounds_mm"]]
    outer = _shell_planes(bounds)
    actual = _shell_faces(nx, faces)
    if len(set(outer)) != 6 or set(actual) != set(outer):
        raise ValueError("shell requires an axis-aligned box")
    opening = outer.index(actual[p["index"]])
    axis = opening % 3
    t = p["thickness"]
    inner = [v + (t if i < 3 else -t) for i, v in enumerate(bounds)]
    inner[opening] = bounds[opening]
    a, b, h = [inner[i + 3] - inner[i] for i in ((axis+1)%3, (axis+2)%3, axis)]
    if min(a, b, h) <= 0.01 or t <= 0.01:
        raise ValueError("wall and remaining cavity must exceed 0.01 mm")
    cavity = _shell_planes([round(n, 5) for n in inner])
    outer[opening] = outer[opening] | cavity.pop(opening)
    volume = initial["volume_mm3"] - a * b * h
    area = initial["area_mm2"] + 2 * (a + b) * h
    return set(outer + cavity), volume, area


def _shell(ops, nx, part, before, p, expected):
    uf = nx.UF.UFSession.GetUFSession()
    key = p["target"]
    target = before[key]
    faces = list(target.GetFaces())
    if ops.snapshot(part, uf, before, captured_faces={key: faces}) != expected:
        raise ValueError("shell face changed, inspect again")
    face = faces[p["index"]]
    desired, volume, area = _shell_expected(nx, faces, ops.measure(uf, target), p)
    others = set(before) - {key}
    untouched = ops.snapshot(part, uf, {i: before[i] for i in others})
    with managed(part.Features.CreateShellBuilder(nx.Features.Feature.Null)) as b:
        b.Body = target
        b.Tolerance = 0.01
        b.TgtPierceOption = False
        b.DefaultThickness.RightHandSide = ops.length(p["thickness"])
        collector = part.ScCollectors.CreateCollector()
        collector.ReplaceRules([part.ScRuleFactory.CreateRuleFaceDumb([face])], False)
        b.RemovedFacesCollector = collector
        chosen = b.RemovedFacesCollector
        if chosen is None or [obj.Tag for obj in chosen.GetObjects()] != [face.Tag]:
            raise RuntimeError("shell selection does not match reviewed face")
        if b.CommitFeature() is None:
            raise RuntimeError("shell was not created")
    after = ops.bodies(part)
    if after.keys() != before.keys() or ops.snapshot(
        part, uf, {i: after[i] for i in others}
    ) != untouched:
        raise RuntimeError("shell replaced target or changed other solids")
    result = ops.measure(uf, after[key])
    if (
        result["face_count"] != 11
        or result["edge_count"] != 24
        or set(_shell_faces(nx, after[key].GetFaces())) != desired
        or not math.isclose(result["volume_mm3"], volume, rel_tol=1e-6, abs_tol=1e-5)
        or not math.isclose(result["area_mm2"], area, rel_tol=1e-6, abs_tol=1e-5)
    ):
        raise RuntimeError("shell opening or wall thickness did not match")


def surface(ops, nx, part, k, p, expected):
    null = nx.Features.Feature.Null
    before = ops.bodies(part)
    if k == "loft":
        prior = {str(b.Tag) for b in sheets(part)}
        with managed(
            part.Features.CreateThroughCurvesBuilder(nx.Features.ThroughCurves.Null)
        ) as b:
            types = nx.Features.ThroughCurvesBuilder.BodyPreferenceTypes
            b.BodyPreference = types.Solid if p["body"] == "solid" else types.Sheet
            for row in p["profiles"]:
                x, y, z, radius = (float(row[key]) for key in ("x", "y", "z", "r"))
                pos = nx.Point3d(x, y, z)
                arc = part.Curves.CreateArc(
                    pos,
                    nx.Vector3d(1.0, 0.0, 0.0),
                    nx.Vector3d(0.0, 1.0, 0.0),
                    radius,
                    0.0,
                    2 * math.pi,
                )
                section = part.Sections.CreateSection(0.001, 0.001, 0.5)
                rule = part.ScRuleFactory.CreateRuleCurveDumb([arc])
                seed = nx.Point3d(x + radius, y, z)
                section.AddToSection(
                    [rule],
                    arc,
                    nx.NXObject.Null,
                    nx.NXObject.Null,
                    seed,
                    nx.Section.Mode.Create,
                )
                b.SectionsList.Append(section)
            b.CommitFeature()
        if p["body"] == "sheet":
            if len({str(b.Tag) for b in sheets(part)} - prior) != 1:
                raise RuntimeError("expected one new sheet")
            return
    elif k == "shell":
        _shell(ops, nx, part, before, p, expected)
        return
    else:
        target = find(sheets(part), p["target"])
        with managed(part.Features.CreateThickenBuilder(null)) as b:
            b.FaceCollector.ReplaceRules(
                [part.ScRuleFactory.CreateRuleFaceDumb(list(target.GetFaces()))], False
            )
            b.FirstOffset.RightHandSide = ops.length(p["thickness"])
            b.Tolerance = 0.01
            b.SecondOffset.RightHandSide = "0"
            b.ReverseDirection = p["reverse"]
            b.CommitFeature()
    after = ops.bodies(part)
    if len(after) != len(before) + 1 or not before.keys() < after.keys():
        raise RuntimeError("expected one additional solid")


def drawing(nx, part, k, p):
    if k == "sheet":
        if any(s.Name == p["name"] for s in part.DrawingSheets):
            raise ValueError("sheet name exists")
        model = part.ModelingViews.FindObject(p["model_view"])
        spec = nx.Drawings.DrawingSheetBuilder
        w, h = SIZES[p["size"]]
        with managed(
            part.DrawingSheets.DrawingSheetBuilder(nx.Drawings.DrawingSheet.Null)
        ) as b:
            b.Name = p["name"]
            b.Units = spec.SheetUnits.Metric
            b.AutoStartViewCreation = False
            b.Option = spec.SheetOption.CustomSize
            b.Length, b.Height = w, h
            b.ScaleNumerator, b.ScaleDenominator = p["scale"], 1.0
            angle = spec.SheetProjectionAngle
            b.ProjectionAngle = (
                angle.First if p["projection"] == "first" else angle.Third
            )
            sheet = b.Commit()
        sheet.Open()
        with managed(
            part.DraftingViews.CreateBaseViewBuilder(nx.Drawings.BaseView.Null)
        ) as b:
            b.SelectModelView.SelectedView = model
            b.Scale.Numerator, b.Scale.Denominator = p["scale"], 1.0
            b.Placement.Placement.SetValue(
                nx.Point.Null, nx.View.Null, nx.Point3d(w / 2, h / 2, 0.0)
            )
            b.Commit()
        if not drawing_views(part):
            raise RuntimeError("base view missing")
        return
    view = find(drawing_views(part), p["view"])
    edges = list(find(part.Bodies, p["target"]).GetEdges())
    old = {str(d.Tag) for d in part.Dimensions}
    if k == "radial":
        edge = edges[p["index"]]
        with managed(part.Dimensions.CreateRadialDimensionBuilder(None)) as b:
            methods = nx.Annotations.DimensionMeasurementBuilder.MeasurementMethod
            b.Measurement.Method = (
                methods.Radial if p["measurement"] == "radius" else methods.Diametral
            )
            b.FirstAssociativity.SetValue(edge, view, edge.GetVertices()[0])
            b.Origin.Origin.SetValue(
                None, nx.View.Null, nx.Point3d(p["x"], p["y"], 0.0)
            )
            b.Commit()
        added = [d for d in part.Dimensions if str(d.Tag) not in old]
        if len(added) != 1 or not math.isclose(
            float(added[0].ComputedSize), p["expected"], abs_tol=1e-5, rel_tol=1e-6
        ):
            raise RuntimeError("radial dimension did not match expected size")
        return
    with managed(part.Dimensions.CreateRapidDimensionBuilder(None)) as b:
        methods = nx.Annotations.DimensionMeasurementBuilder.MeasurementMethod
        b.Measurement.Method = (
            methods.Horizontal if p["measurement"] == "horizontal" else methods.Vertical
        )
        for slot, i in (
            (b.FirstAssociativity, p["first"]),
            (b.SecondAssociativity, p["second"]),
        ):
            edge = edges[i]
            if edge.SolidEdgeType != nx.Edge.EdgeType.Linear:
                raise ValueError("select straight edges only")
            a, c = edge.GetVertices()
            mid = nx.Point3d((a.X + c.X) / 2, (a.Y + c.Y) / 2, (a.Z + c.Z) / 2)
            slot.SetValue(
                nx.InferSnapType.SnapType.Mid, edge, view, mid, None, None, mid
            )
        b.Origin.Origin.SetValue(None, nx.View.Null, nx.Point3d(p["x"], p["y"], 0.0))
        b.Commit()
    added = [d for d in part.Dimensions if str(d.Tag) not in old]
    if len(added) != 1 or not 0 < float(added[0].ComputedSize) < math.inf:
        raise RuntimeError("expected a measurable dimension")


def _ap214_header(path):
    # Accept the AP214 edition emitted by our NX 1872 exporter. Other schemas
    # need independent translator checks. Bound the scan to the header.
    with path.open("rb") as stream:
        header = stream.read(65536)
    lexer = re.compile(rb"""(?s)/\*.*?\*/|'(?:[^']|'')*'|\s+|;|[^/;'\s]+""")
    records, tokens = [], []
    offset = 0
    while len(records) < 6:
        match = lexer.match(header, offset)
        if not match:
            return False
        offset = match.end()
        token = match.group()
        if token == b";":
            records.append(b" ".join(tokens))
            tokens = []
        elif not token.isspace() and not token.startswith(b"/*"):
            tokens.append(token)
    return (
        records[:2] == [b"ISO-10303-21", b"HEADER"]
        and re.fullmatch(rb"FILE_DESCRIPTION\s*\(.*\)", records[2], re.S)
        and re.fullmatch(rb"FILE_NAME\s*\(.*\)", records[3], re.S)
        and re.fullmatch(
            rb"FILE_SCHEMA\s*\(\s*\(\s*'AUTOMOTIVE_DESIGN\s+"
            rb"\{\s*1\s+0\s+10303\s+214\s+3\s+1\s+1\s+1\s*\}'\s*\)\s*\)",
            records[4],
        )
        and records[5] == b"ENDSEC"
    )


def _import_settings(dex, path):
    if callable(getattr(dex, "CreateStepImporter", None)):
        return None
    if not callable(getattr(dex, "CreateStep214Importer", None)) or not _ap214_header(path):
        raise ValueError("legacy import requires NX AP214 automotive design STEP")
    settings = Path(os.environ.get("UGII_BASE_DIR", "")) / "STEP214UG" / "step214ug.def"
    if not settings.is_absolute() or settings.resolve() != settings or not settings.is_file():
        raise ValueError("missing or unexpected STEP214 import settings")
    return settings


def _import_step(nx, dex, scratch):
    settings = _import_settings(dex, scratch)
    if settings is None:
        with managed(dex.CreateStepImporter()) as b:
            b.ImportTo = nx.StepImporter.ImportToOption.WorkPart
            b.InputFile = str(scratch)
            b.ProcessHoldFlag = True
            b.Commit()
        return
    with managed(dex.CreateStep214Importer()) as b:
        b.ImportTo = nx.Step214Importer.ImportToOption.WorkPart
        b.FileOpenFlag = False
        b.SettingsFile = str(settings)
        b.InputFile = str(scratch)
        # NX 1872 needs a translator output even when targeting the work part.
        b.OutputFile = str(scratch.parent / "scratch.prt")
        b.FlattenAssembly = True
        b.ObjectTypes.Solids = True
        b.ProcessHoldFlag = True
        b.Commit()


def exchange(nx, session, k, p):
    path = step_path(p["path"])
    path.parent.mkdir(mode=0o700, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=str(path.parent)) as temp:
        scratch = Path(temp) / "exchange.stp"
        if k in ("import_step", "import_bound"):
            shutil.copyfile(str(path), str(scratch))
            if step_digest(scratch) != p["digest"]:
                raise ValueError("STEP changed during review")
            part = session.Parts.Work
            _import_step(nx, session.DexManager, scratch)
            if session.Parts.Work.Tag != part.Tag or not any(True for _ in part.Bodies):
                raise RuntimeError("import did not populate work part")
            if k == "import_bound":
                bodies = list(part.Bodies)
                if (session.Parts.Display.Tag != part.Tag or not 1 <= len(bodies) <= 32
                        or not all(body.IsSolidBody for body in bodies)
                        or part.ComponentAssembly.RootComponent is not None
                        or step_digest(path) != p["digest"]):
                    raise RuntimeError("expected unchanged STEP source and 1..32 imported solids")
                if p["fit"]:
                    part.ModelingViews.WorkView.Fit()
        else:
            source = _export_source(nx, session, path.parent)
            with managed(session.DexManager.CreateStepCreator()) as b:
                install = os.environ.get("UGII_BASE_DIR")
                if install:
                    settings = Path(install) / "STEP214UG" / "ugstep214.def"
                    if settings.is_file():
                        if not settings.is_absolute() or settings.resolve() != settings:
                            raise ValueError("unexpected STEP settings path")
                        b.SettingsFile = str(settings)
                b.ExportAs = nx.StepCreator.ExportAsOption.Ap214
                b.ExportFrom = nx.StepCreator.ExportFromOption.ExistingPart
                b.FileSaveFlag = False
                b.InputFile = source[1]
                b.OutputFile = str(scratch)
                b.ObjectTypes.Solids = True
                b.ObjectTypes.Surfaces = False
                b.ProcessHoldFlag = True
                b.Commit()
            finished = _stable_step(scratch)
            if source != _export_source(nx, session, path.parent):
                raise ValueError("work part changed during export")
            if _stamp(scratch.lstat()) != finished[0]:
                raise ValueError("STEP changed before publishing")
            # Publish only a finished file. Hard-link creation never replaces a destination.
            os.link(str(scratch), str(path))


def apply(ops, nx, session, job, mark):
    k, p = job["kind"], job["params"]
    part = session.Parts.Work
    if k in ("counterbore", "countersink"):
        cut(ops, nx, part, p)
    elif k in ("shell", "loft", "thicken"):
        surface(ops, nx, part, k, p, job["snapshot"])
    elif k == "helix":
        with managed(part.Features.CreateHelixBuilder(nx.Features.Helix.Null)) as b:
            b.SizeOption = b.SizeOptions.Diameter
            b.SizeLaw.Value.RightHandSide = ops.length(p["diameter"])
            b.LengthMethod = b.LengthMethods.Turns
            b.NumberOfTurns = ops.length(p["turns"])
            b.PitchLaw.Value.RightHandSide = ops.length(p["pitch"])
            if b.CommitFeature() is None:
                raise RuntimeError("helix was not created")
    elif k == "dimensions":
        update_dimensions(ops, nx, session, job, mark)
    elif k == "param":
        items = {e.Name: e for e in find(part.Features, p["target"]).GetExpressions()}
        for name, val in p["values"].items():
            items[name].RightHandSide = ops.length(val)
        if session.UpdateManager.DoUpdate(mark) != 0:
            raise RuntimeError("NX update returned errors")
        for name, val in p["values"].items():
            if not math.isclose(float(items[name].RightHandSide), val, abs_tol=1e-10):
                raise RuntimeError("parameter readback failed")
    elif k in ("color", "face_color"):
        body = find(part.Bodies, p["target"])
        targets = (
            [body]
            if k == "color"
            else [find(body.GetFaces(), key) for key in p["faces"]]
        )
        original_color = body.Color
        style = session.DisplayManager.NewDisplayModification()
        try:
            style.ApplyToAllFaces = k == "color"
            style.NewColor = p["color"]
            style.Apply(targets)
        finally:
            style.Dispose()
        if k == "color":
            targets.extend(body.GetFaces())
        elif body.Color != original_color:
            raise RuntimeError("face colour changed the body colour")
        if any(obj.Color != p["color"] for obj in targets):
            raise RuntimeError("colour readback failed")
    elif k == "view":
        view = part.ModelingViews.WorkView
        if p["orient"] == "fit":
            view.Fit()
        else:
            view.Orient(
                getattr(nx.View.Canned, VIEWS[p["orient"]]), nx.View.ScaleAdjustment.Fit
            )
    elif k == "project":
        views = drawing_views(part)
        old = {str(v.Tag) for v in views}
        parent = find(views, p["view"])
        with managed(
            part.DraftingViews.CreateProjectedViewBuilder(
                nx.Drawings.ProjectedView.Null
            )
        ) as b:
            b.Parent.View.Value = parent
            b.Placement.Placement.SetValue(
                nx.Point.Null, nx.View.Null, nx.Point3d(p["x"], p["y"], 0.0)
            )
            b.Commit()
        sheet_id, current, _ = view_state(part)
        tags = {str(v.Tag) for v in current}
        if sheet_id != p["sheet"] or not old < tags or len(tags) != len(old) + 1:
            raise RuntimeError("expected a single new view on the same sheet")
    elif k == "refresh":
        sheet = part.DrawingSheets.CurrentDrawingSheet
        part.DraftingViews.UpdateViews(
            nx.Drawings.DraftingViewCollection.ViewUpdateOption.OutOfDate, sheet
        )
        if view_state(part)[2] != job["snapshot"]:
            raise RuntimeError("sheet or view set changed during refresh")
    elif k in ("sheet", "dimension", "radial"):
        drawing(nx, part, k, p)
    elif k in ("import_step", "import_bound", "export_step"):
        exchange(nx, session, k, p)
    else:
        raise ValueError("unknown task")
