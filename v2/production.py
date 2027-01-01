"""Fixed manufacturing tasks. Compatible with the embedded Python 3.7 interpreter."""

import hashlib
import json
import math
import os
import re
import struct
import tempfile
from pathlib import Path

ROTARY = {"shaft", "tube", "vpulley"}
NOTES = {"note", "roughness", "title"}
FORMATS = {"pdf", "stl"}


def positive(x):
    if type(x) not in (int, float) or not 0.01 <= x <= 100000:
        raise ValueError("expected 0.01..100000 mm")
    return float(x)


def fields(data, keys):
    if not isinstance(data, dict) or set(data) != set(keys.split()):
        raise ValueError("unexpected fields")


def profile(kind, p):
    """Piecewise-linear outer radius versus axial position and a constant bore."""
    if kind == "tube":
        fields(p, "od id h origin dir")
        r = positive(p["od"]) / 2
        bore = positive(p["id"]) / 2
        points = [(0.0, r), (positive(p["h"]), r)]
    elif kind == "shaft":
        fields(p, "segments origin dir")
        rows = p["segments"]
        if not isinstance(rows, list) or not 1 <= len(rows) <= 24:
            raise ValueError("use 1..24 shaft segments")
        points = []
        x = 0.0
        bore = 0.0
        for row in rows:
            fields(row, "d l")
            r = positive(row["d"]) / 2
            if points and abs(points[-1][1] - r) < 0.01:
                raise ValueError("merge equal adjacent segments")
            points.append((x, r))
            x += positive(row["l"])
            points.append((x, r))
        positive(x)
    elif kind == "vpulley":
        fields(p, "outer_d bore grooves angle depth pitch margin origin dir")
        r = positive(p["outer_d"]) / 2
        bore = positive(p["bore"]) / 2
        depth = positive(p["depth"])
        spacing = positive(p["pitch"])
        margin = positive(p["margin"])
        count = p["grooves"]
        angle = positive(p["angle"])
        if type(count) is not int or not 1 <= count <= 16 or not 5 <= angle <= 150:
            raise ValueError("invalid groove count or included angle")
        # A flat root is 20% of pitch. Each side is inclined by half the included angle.
        flank = depth * math.tan(math.radians(angle / 2))
        land = spacing * 0.4 - flank
        if min(land, flank) < 0.01:
            raise ValueError("grooves overlap or flank is too short")
        points = [(0.0, r)]
        for i in range(count):
            x = margin + i * spacing
            points.extend(
                [
                    (x + land, r),
                    (x + 0.4 * spacing, r - depth),
                    (x + 0.6 * spacing, r - depth),
                    (x + spacing - land, r),
                ]
            )
        points.append((positive(2 * margin + count * spacing), r))
    else:
        raise ValueError("unsupported contour")
    if min(y for _, y in points) - bore < 0.01:
        raise ValueError("insufficient radial wall")
    v = math.pi * math.fsum(
        (b - a) * ((r * r + r * s + s * s) / 3 - bore * bore)
        for (a, r), (b, s) in zip(points, points[1:])  # noqa: RUF007 - NX Python 3.7
    )
    return points + [(points[-1][0], bore), (0.0, bore)], v


def _lightening(p):
    """Distinct axial holes in the full-width annulus, starting on +Y."""
    if "light_holes" not in p:
        return [], 0.0
    count = p["light_holes"]
    if type(count) is not int or not 2 <= count <= 32:
        raise ValueError("expected 2..32 lightening holes")
    r, d = positive(p["light_r"]), positive(p["light_d"])
    if (r - d/2 <= p["hub_d"]/2 + 0.1 or r + d/2 >= p["pitch_d"]/2 - 8.5 - 0.1
            or 2*r*math.sin(math.pi/count) <= d + 0.1):
        raise ValueError("lightening holes need >0.1 mm clearance to hub, roots and neighbors")
    width = 25.0 + 19*(p["grooves"]-1)
    angles = (2*math.pi*i/count for i in range(count))
    cutters = [dict(origin=[-width/2-1, r*math.cos(a), r*math.sin(a)],
                    dir=[1., 0., 0.], d=d, h=width+2) for a in angles]
    return cutters, math.pi * (d/2)**2 * width


def keyed_profile(p):
    """Belt pulley along X, centered on the origin. All coordinates in mm."""
    extra = " light_holes light_r light_d" if isinstance(p, dict) and "light_holes" in p else ""
    fields(p, "pitch_d bore grooves angle hub_d hub_w key_w key_h" + extra)
    n = p["grooves"]
    if type(n) is not int or not 1 <= n <= 16:
        raise ValueError("expected 1..16 grooves")
    radius = positive(p["pitch_d"]) / 2 + 3.5
    inner = positive(p["bore"]) / 2
    hub = positive(p["hub_d"]) / 2
    half_key = positive(p["key_w"]) / 2
    height = positive(p["key_h"])
    angle = positive(p["angle"])
    width = 25.0 + 19 * (n - 1)
    span = positive(p["hub_w"])
    if (not 20 <= angle <= 50 or radius > 5000 or span > 5000 or span < width
            or 0 < span - width < 0.1 or hub >= radius - 12.1
            or inner <= 1.1 or half_key >= inner or height <= 1.01
            or math.hypot(half_key, inner - 1 + height) >= hub - 0.1
            or math.hypot(half_key, inner - 1) >= inner - 0.01):
        raise ValueError("incompatible groove, hub, bore or key dimensions")
    slope = math.tan(math.radians(angle / 2))
    top, foot = 7 + 3.5*slope, 7 - 8.5*slope
    r = radius - 12
    points = [(-width/2, radius)]
    for i in range(n):
        c = -width/2 + 12.5 + 19*i
        points.extend([(c-top, radius), (c-foot, r), (c+foot, r), (c+top, radius)])
    points.append((width/2, radius))
    volume = math.pi * math.fsum((b-a) * ((u*u + u*v + v*v)/3 - inner*inner)
                                for (a,u), (b,v) in zip(points, points[1:]))
    if span > width:
        points.extend([(width/2, hub), (span/2, hub)])
        volume += math.pi * (span-width) * (hub*hub-inner*inner)
    points.extend([(span/2, inner), (-span/2, inner)])
    if span > width:
        points.extend([(-span/2, hub), (-width/2, hub)])
    # Only the portion of the rectangular tool outside the circular bore removes material.
    arc = half_key * math.sqrt(inner**2 - half_key**2) + inner**2 * math.asin(half_key/inner)
    removed = (2*half_key*(inner-1+height) - arc) * span
    cutter = dict(origin=[-span/2-1, -half_key, inner-1], l=span+2, w=2*half_key, h=height)
    holes, per_hole = _lightening(p)
    return points, volume-removed-len(holes)*per_hole, cutter


def keyed_turn(ops, nx, part, uf, params):
    polygon, expected, cutter = keyed_profile(params)
    holes, per_hole = _lightening(params)
    prior = ops.bodies(part)
    if len(prior) > 30:
        raise ValueError("need room for pulley and cutter")
    untouched = ops.snapshot(part, uf, prior) if prior else None
    revolve_polygon(ops, nx, part, uf, polygon, [0., 0., 0.], [1., 0., 0.])
    turned = ops.bodies(part)
    key, = turned.keys() - prior
    ops.create(nx, part, "box", cutter)
    tmp = ops.bodies(part)
    tool, = tmp.keys() - turned.keys()
    ops.combine(nx, part, tmp[key], tmp[tool], "subtract")
    result = ops.bodies(part)
    if result.keys() != turned.keys() or not prior.keys() < result.keys():
        raise RuntimeError("keyed pulley failed identity check")
    reading = ops.measure(uf, result[key])
    if not math.isclose(reading["volume_mm3"], expected + len(holes)*per_hole,
                        rel_tol=1e-7, abs_tol=0.001):
        raise RuntimeError("keyed pulley failed volume check")
    for hole in holes:
        previous = reading
        ops.create(nx, part, "cylinder", hole)
        tmp = ops.bodies(part)
        tool, = tmp.keys() - turned.keys()
        if not turned.keys() < tmp.keys():
            raise RuntimeError("lost body during hole creation")
        ops.combine(nx, part, tmp[key], tmp[tool], "subtract")
        result = ops.bodies(part)
        if result.keys() != turned.keys():
            raise RuntimeError("pulley cut failed identity check")
        reading = ops.measure(uf, result[key])
        area = math.pi * hole["d"] * (hole["h"] - 2 - hole["d"]/2)
        if (not math.isclose(previous["volume_mm3"] - reading["volume_mm3"],
                             per_hole, rel_tol=1e-5, abs_tol=1e-9)
                or not math.isclose(reading["area_mm2"] - previous["area_mm2"],
                                    area, rel_tol=1e-5, abs_tol=1e-6)
                or reading["face_count"] != previous["face_count"] + 1
                or reading["edge_count"] != previous["edge_count"] + 2):
            raise RuntimeError("expected one isolated axial pulley hole")
    if not math.isclose(reading["volume_mm3"], expected, rel_tol=1e-7, abs_tol=0.001):
        raise RuntimeError("unexpected final pulley volume")
    if prior and ops.snapshot(part, uf, {k: result[k] for k in prior}) != untouched:
        raise RuntimeError("pulley operation changed other solids")


def steps(job):
    if job["kind"] not in ("batch", "script"):
        return [{"op": job["kind"], "params": job["params"]}]
    fields(job["params"], "ops part" if job["kind"] == "script" else "ops")
    items = job["params"]["ops"]
    if not isinstance(items, list) or not 1 <= len(items) <= 12:
        raise ValueError("batch size must be 1..12")
    return items


def export_path(name, kind):
    if (
        kind not in FORMATS
        or not isinstance(name, str)
        or not re.fullmatch(
            r"[A-Za-z0-9_\-\u4e00-\u9fff]{1,64}\." + kind, name, re.IGNORECASE
        )
    ):
        raise ValueError("use a simple filename with matching extension")
    if re.fullmatch(
        "CON|PRN|AUX|NUL|COM[0-9]|LPT[0-9]", name.split(".")[0], re.IGNORECASE
    ):
        raise ValueError("reserved filename")
    root = Path.home() / ".nxak-v2" / "test-parts"
    out = root / name
    if root.resolve() != root.absolute() or out.is_symlink() or out.exists():
        raise ValueError("choose a new filename in test-parts")
    return out


def note_rows(part):
    rows = [(str(n.Tag), list(n.GetText())) for n in part.Notes]
    return sorted(rows)


def note_stamp(part, rows):
    return hashlib.sha256(
        json.dumps([os.getpid(), str(part.Tag), rows], ensure_ascii=True).encode()
    ).hexdigest()


def validate(ops, job):
    fields(job, "op kind params")
    if job["op"] != "production":
        raise ValueError("unknown task")
    k, p = job["kind"], job["params"]
    if k == "script":
        fields(p, "ops part")
        ops.tag(p["part"])
    if k == "delete_note":
        fields(p, "id text snapshot")
        ops.tag(p["id"])
        if (
            not isinstance(p["text"], str)
            or not 1 <= len(p["text"]) <= 140
            or not p["text"].isprintable()
            or "<" in p["text"]
            or ">" in p["text"]
            or not re.fullmatch("[a-f0-9]{64}", p["snapshot"])
        ):
            raise ValueError("expected an exact short plain note and snapshot")
        return []
    if k in ("pdf", "note") and isinstance(p, dict) and "sheet_id" in p:
        ops.tag(p["sheet_id"])
        p = {key: value for key, value in p.items() if key != "sheet_id"}
    if k in FORMATS:
        if k == "stl" and isinstance(p, dict) and "snapshot" in p:
            fields(p, "filename snapshot")
            if not isinstance(p["snapshot"], str) or not re.fullmatch(
                "[0-9a-f]{64}", p["snapshot"]
            ):
                raise ValueError("expected STL snapshot from nx_measure")
        else:
            fields(p, "filename sheet" if k == "pdf" else "filename")
        export_path(p["filename"], k)
        if k == "pdf" and (
            not isinstance(p["sheet"], str)
            or not p["sheet"].isprintable()
            or len(p["sheet"]) > 80
        ):
            raise ValueError("provide current sheet name")
        return []
    if k in NOTES:
        fields(p, "lines x y sheet")
        ops.scalar(p["x"])
        ops.scalar(p["y"])
        if (
            not isinstance(p["sheet"], str)
            or not p["sheet"].isprintable()
            or len(p["sheet"]) > 80
        ):
            raise ValueError("provide current sheet name")
        lines = p["lines"]
        if (
            not isinstance(lines, list)
            or not 1 <= len(lines) <= 6
            or any(
                not isinstance(line, str)
                or not 1 <= len(line) <= 80
                or not line.isprintable()
                or "<" in line
                or ">" in line
                for line in lines
            )
        ):
            raise ValueError("use 1..6 plain text lines without NX markup")
        return []
    if k == "keyed_pulley":
        return [keyed_profile(p)[1]]
    volumes = []
    for item in steps(job):
        fields(item, "op params")
        kind, data = item["op"], item["params"]
        if kind in ROTARY:
            _, v = profile(kind, data)
            ops.vector(data["origin"])
            ops.axis(data["dir"])
        elif kind in ops.SHAPES:
            ops.validate(
                {"op": "solid", "kind": kind, "params": data, "snapshot": None}
            )
            v = ops.volume(kind, data)
        else:
            raise ValueError("only independent new bodies in a batch")
        volumes.append(v)
    return volumes


def check(ops, nx, session, job):
    validate(ops, job)
    part = session.Parts.Work
    if (
        part is None
        or part.Tag != session.Parts.Display.Tag
        or part.PartUnits != nx.BasePart.Units.Millimeters
    ):
        raise ValueError("display a metric work part")
    k = job["kind"]
    if k == "script" and str(part.Tag) != job["params"]["part"]:
        raise ValueError("wrong work part")
    if k == "delete_note":
        p = job["params"]
        rows = note_rows(part)
        if (
            len(rows) > 30
            or (p["id"], [p["text"]]) not in rows
            or note_stamp(part, rows) != p["snapshot"]
        ):
            raise ValueError(
                "select one unchanged single-line note from a complete list"
            )
        if session.UpdateManager.GetDeleteList():
            raise ValueError("pending NX deletions")
        return part.Tag, p["snapshot"]
    if k in NOTES or k == "pdf":
        sheet = part.DrawingSheets.CurrentDrawingSheet
        if (sheet is None or sheet.Name != job["params"]["sheet"]
                or job["params"].get("sheet_id", str(sheet.Tag)) != str(sheet.Tag)):
            raise ValueError("current sheet changed")
        return part.Tag, sheet.Tag
    selection = ops.bodies(part)
    if k == "stl":
        if not selection:
            raise ValueError("no solid to export")
    elif len(selection) + len(steps(job)) > 32:
        raise ValueError("result exceeds 32 solids")
    stamp = ops.snapshot(part, nx.UF.UFSession.GetUFSession(), selection)
    if k == "stl" and job["params"].get("snapshot", stamp) != stamp:
        raise ValueError("STL source changed, measure again")
    return part.Tag, stamp


def turn(ops, nx, part, uf, kind, p):
    polygon, _ = profile(kind, p)
    origin = ops.vector(p["origin"])
    axis = ops.axis(p["dir"])
    revolve_polygon(ops, nx, part, uf, polygon, origin, axis)


def revolve_polygon(ops, nx, part, uf, polygon, origin, axis):
    x, y, z = axis
    radial = ops.axis([-y, x, 0.0] if abs(z) < 0.9 else [0.0, -z, y])
    vertices = [
        nx.Point3d(
            *(origin[i] + along * axis[i] + radius * radial[i] for i in range(3))
        )
        for along, radius in polygon
    ]
    curves = [
        part.Curves.CreateLine(a, b)
        for a, b in zip(vertices, vertices[1:] + vertices[:1])
    ]
    uf.Modl.CreateRevolved(
        [c.Tag for c in curves],
        ["0", "360"],
        origin,
        axis,
        uf.Modl.FeatureSigns.NULLSIGN,
    )


def _verify_mesh(stream, count, measurements):
    # Count unmatched oriented edges and integrate tetrahedra around a local
    # origin to reduce cancellation for parts far from the coordinate origin.
    if count > 500000:
        raise ValueError("STL exceeds the 500000 triangle verification limit")
    boundary = {}
    origin = None
    volume = 0.0
    mins, maxs = [math.inf] * 3, [-math.inf] * 3
    for _ in range(count):
        data = struct.unpack("<12f2x", stream.read(50))
        if not all(math.isfinite(v) for v in data):
            raise ValueError("invalid STL coordinates")
        a, b, c = data[3:6], data[6:9], data[9:12]
        for start, end in ((a, b), (b, c), (c, a)):
            for i, value in enumerate(start):
                mins[i] = min(mins[i], value)
                maxs[i] = max(maxs[i], value)
            edge = (start, end) if start < end else (end, start)
            balance = boundary.get(edge, 0) + (1 if start < end else -1)
            if balance:
                boundary[edge] = balance
            else:
                del boundary[edge]
        origin = origin or a
        x, y, z = (a[i] - origin[i] for i in range(3))
        u, v, w = (b[i] - a[i] for i in range(3))
        r, s, t = (c[i] - a[i] for i in range(3))
        dx, dy, dz = v * t - w * s, w * r - u * t, u * s - v * r
        if not (dx or dy or dz):
            raise ValueError("degenerate STL triangle")
        volume += x * dx + y * dy + z * dz
    if boundary or not volume:
        raise ValueError("STL does not form a closed solid")
    if measurements:
        expected = sum(item["volume_mm3"] for item in measurements)
        if not math.isclose(abs(volume) / 6, expected, rel_tol=0.02):
            raise ValueError("STL volume does not match selected solids")
        for i in range(3):
            lo = min(item["bounds_mm"][i] for item in measurements)
            hi = max(item["bounds_mm"][i + 3] for item in measurements)
            if mins[i] < lo - 0.06 or maxs[i] > hi + 0.06:
                raise ValueError("STL outside selected bounds")


def _stl_source(ops, nx, session, expected):
    part = session.Parts.Work
    if (
        part is None
        or part.Tag != session.Parts.Display.Tag
        or part.PartUnits != nx.BasePart.Units.Millimeters
    ):
        raise ValueError("display a metric work part")
    selection = ops.bodies(part)
    uf = nx.UF.UFSession.GetUFSession()
    readings = {key: ops.measure(uf, obj) for key, obj in selection.items()}
    if not selection or (part.Tag, ops.snapshot(part, uf, selection, readings)) != expected:
        raise ValueError("STL source changed, measure again")
    return selection, list(readings.values())


def verify_file(path, kind, measurements=None):
    size = path.stat().st_size
    with path.open("rb") as f:
        if kind == "pdf":
            if size < 16 or f.read(5) != b"%PDF-":
                raise ValueError("missing PDF header")
            f.seek(max(0, size - 1024))
            if not f.read().rstrip().endswith(b"%%EOF"):
                raise ValueError("incomplete PDF")
        else:
            if size < 134:
                raise ValueError("empty binary STL")
            f.seek(80)
            count = struct.unpack("<I", f.read(4))[0]
            if size != 84 + 50 * count:
                raise ValueError("truncated binary STL")
            _verify_mesh(f, count, measurements)


def export(ops, nx, session, k, p, expected):
    part = session.Parts.Work
    target = export_path(p["filename"], k)
    target.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    measurements = None
    with tempfile.TemporaryDirectory(dir=str(target.parent)) as folder:
        scratch = Path(folder) / ("result." + k)
        if k == "pdf":
            b = part.PlotManager.CreatePrintPdfbuilder()
            try:
                b.Units = nx.PrintPDFBuilder.UnitsOption.Metric
                b.Size = nx.PrintPDFBuilder.SizeOption.FullScale
                b.Append = False
                b.OutputText = nx.PrintPDFBuilder.OutputTextOption.Text
                b.SourceBuilder.SetSheets([part.DrawingSheets.CurrentDrawingSheet])
                b.Filename = str(scratch)
                b.Commit()
            finally:
                b.Destroy()
        else:
            selection, measurements = _stl_source(ops, nx, session, expected)
            b = session.DexManager.CreateStlCreator()
            try:
                b.ProcessHoldFlag = True
                b.ErrorMessageDisplay = False
                b.OutputType = nx.STLCreator.OutputTypeEnum.Binary
                b.OutputFile = str(scratch)
                b.ChordalTol = 0.05
                b.AdjacencyTol = 0.05
                b.AutoNormalGen = True
                chosen = b.ExportSelectionBlock
                for obj in selection.values():
                    if not chosen.Add(obj):
                        raise RuntimeError("STL selection failed")
                if sorted(str(o.Tag) for o in chosen.GetArray()) != sorted(selection):
                    raise RuntimeError("STL selection changed")
                b.Commit()
            finally:
                b.Destroy()
        if scratch.is_symlink() or not scratch.is_file() or scratch.stat().st_nlink != 1:
            raise ValueError("expected one new export file")
        verify_file(scratch, k, measurements)
        if k == "stl":
            _stl_source(ops, nx, session, expected)
        os.link(str(scratch), str(target))


def apply(ops, nx, session, job, mark=None):
    source = check(ops, nx, session, job)
    part = session.Parts.Work
    k, p = job["kind"], job["params"]
    if k == "delete_note":
        if mark is None:
            raise ValueError("undo mark required")
        expected = [row for row in note_rows(part) if row[0] != p["id"]]
        target = next(n for n in part.Notes if str(n.Tag) == p["id"])
        manager = session.UpdateManager
        if (
            manager.AddObjectsToDeleteList([target])
            or manager.DoUpdate(mark)
            or note_rows(part) != expected
        ):
            raise RuntimeError("note deletion not confirmed")
        return
    if k in FORMATS:
        export(ops, nx, session, k, p, source)
        return
    if k in NOTES:
        b = part.Annotations.CreateDraftingNoteBuilder(nx.Annotations.SimpleDraftingAid.Null)
        try:
            b.Text.TextBlock.SetText(p["lines"])
            b.Origin.Origin.SetValue(
                nx.DisplayableObject.Null, nx.View.Null,
                nx.Point3d(float(p["x"]), float(p["y"]), 0.0)
            )
            if b.Commit() is None:
                raise RuntimeError("note creation failed")
        finally:
            b.Destroy()
        return
    uf = nx.UF.UFSession.GetUFSession()
    for index, (item, expected) in enumerate(zip(steps(job), validate(ops, job)), 1):
        try:
            before = set(ops.bodies(part))
            if k == "keyed_pulley":
                keyed_turn(ops, nx, part, uf, item["params"])
            elif item["op"] in ROTARY:
                turn(ops, nx, part, uf, item["op"], item["params"])
            else:
                ops.create(nx, part, item["op"], item["params"])
            after = ops.bodies(part)
            if not before < after.keys() or len(after) != len(before) + 1:
                raise RuntimeError("expected one new solid per operation")
            body = after[next(iter(after.keys() - before))]
            actual = ops.measure(uf, body)["volume_mm3"]
            if not math.isclose(expected, actual, rel_tol=0.001, abs_tol=1e-8):
                raise RuntimeError("unexpected volume; aborting batch")
        except Exception as exc:
            if k in ("batch", "script"):
                error = RuntimeError("batch item {} failed".format(index))
                error.batch_index = index
                raise error from exc
            raise


def read(ops, nx, session, method):
    part = session.Parts.Work
    if (
        part is None
        or part.Tag != session.Parts.Display.Tag
        or part.PartUnits != nx.BasePart.Units.Millimeters
    ):
        raise ValueError("display a metric work part")
    if method == "nx_list_annotations":
        notes = note_rows(part)
        return {
            "snapshot": note_stamp(part, notes),
            "partial": len(notes) > 30,
            "notes": [
                {"id": key, "text": " ".join(lines)[:140]} for key, lines in notes[:30]
            ],
        }
    if not method.startswith("query:") or len(method) > 1024:
        raise ValueError("unknown query")
    args = json.loads(method[6:])
    selected = ops.bodies(part)
    uf = nx.UF.UFSession.GetUFSession()
    if args["op"] == "topology":
        body = selected[ops.tag(args["id"])]
        if args["kind"] not in ("edge", "face") or args["axis"] not in ("x", "y", "z"):
            raise ValueError("unsupported topology")
        i = "xyz".index(args["axis"])
        edge = args["kind"] == "edge"
        objects = body.GetEdges() if edge else body.GetFaces()
        tolerance = ops.scalar(args["tolerance"], 0)
        if not edge and args["length"] is not None:
            raise ValueError("length filter requires edges")
        rows = []
        for index, obj in enumerate(objects):
            bounds = uf.ModlGeneral.AskBoundingBox(obj.Tag)
            center = (bounds[i] + bounds[i + 3]) / 2
            if (
                args["position"] is not None
                and abs(center - ops.scalar(args["position"])) > tolerance
            ):
                continue
            length = obj.GetLength() if edge else None
            if (
                args["length"] is not None
                and abs(length - positive(args["length"])) > tolerance
            ):
                continue
            rows.append(
                {
                    "index": index,
                    "tag": str(obj.Tag),
                    "position_mm": center,
                    "length_mm": length,
                }
            )
            if len(rows) > 80:
                break
        return {
            "matches": rows[:80],
            "partial": len(rows) > 80,
            "snapshot": ops.snapshot(part, uf, selected),
        }
    if args["op"] not in ("distance", "interference", "edges"):
        raise ValueError("unknown query")
    a = selected[ops.tag(args["a"])]
    if args["op"] == "edges":
        edges = a.GetEdges()
        ids = args["indices"]
        if len(ids) != 2 or any(
            type(i) is not int or not 0 <= i < len(edges) for i in ids
        ):
            raise ValueError("edge index outside body")
        a, b = [edges[i] for i in ids]
    else:
        b = selected[ops.tag(args["b"])]
    if a.Tag == b.Tag:
        raise ValueError("select two objects")
    if args["op"] == "interference":
        interface = nx.GeometricAnalysis.SimpleInterference
        checker = part.AnalysisManager.CreateSimpleInterferenceObject()
        try:
            methods = interface.InterferenceMethod
            faces = getattr(methods, "InterferingFaces", None)
            if faces is None:
                faces = getattr(methods, "InterferenceFaces", None)
            if faces is None:
                raise ValueError("face interference analysis unavailable")
            checker.InterferenceType = faces
            checker.FirstBody.Value = a
            checker.SecondBody.Value = b
            try:
                result = checker.PerformCheck()
            finally:
                checker.Reset()
            for name in (
                "InterferenceExists",
                "NoInterference",
                "OnlyEdgesOrFacesInterfere",
            ):
                if result == getattr(interface.Result, name):
                    return {
                        "classification": name,
                        "interferes": name == "InterferenceExists",
                        "contact_only": name == "OnlyEdgesOrFacesInterfere",
                    }
            raise ValueError("inconclusive result")
        finally:
            destroy = getattr(checker, "Destroy", None)
            if callable(destroy):
                destroy()
    distance, p1, p2 = uf.Modeling.AskMinimumDist(
        a.Tag, b.Tag, 0, [0.0] * 3, 0, [0.0] * 3
    )
    if distance < 0 or not all(math.isfinite(x) for x in [distance, *p1, *p2]):
        raise ValueError("invalid measurement")
    return {"distance_mm": distance, "point1_mm": list(p1), "point2_mm": list(p2)}
