"""Run one fixed C# solid Journal through the selected NX runner, independent of NX Python."""

import json
import os
from pathlib import Path
import re
import subprocess

import background_shapes as shapes
import nx_process
import runtime774
from runtime774 import CSHARP_SHAPES as SHAPES, MANAGED_NATIVE as NATIVE
import edit703


def native_proof(request, proof, digest=None):
    kind = request.get("shape")
    extra = {}
    if kind == "native_edit":
        params = request["params"]
        kind, values = edit703.validate(shapes.recipe, params)
        if (kind not in NATIVE or proof.get("source_sha256") != params["source_sha256"]
                or not digest or digest == params["source_sha256"] or proof.get("edited_sha256") != digest):
            raise ValueError("edited copy digest mismatch")
        extra.update(source_sha256=params["source_sha256"], edited_sha256=digest)
    elif kind in NATIVE:
        values = request["params"]
    else:
        return {}
    if proof.get("edit_verified") is not True:
        raise ValueError("missing native edit check")
    rows = edit703.check_values(shapes, kind, values, proof.get("expressions"))
    if kind == "native_sketch":
        dof = proof.get("degrees_of_freedom")
        if proof.get("fully_constrained") is not True or type(dof) is not int or dof != 0:
            raise ValueError("missing fully constrained sketch proof")
        extra.update(fully_constrained=True, degrees_of_freedom=0)
    if kind in ("native_pattern", "native_nodes"):
        holes = proof.get("holes_verified")
        if type(holes) is not int or holes != 6:
            raise ValueError("missing plate hole checks")
        extra.update(holes_verified=6)
        if kind == "native_nodes":
            if proof.get("mirror_verified") is not True or proof.get("pattern_verified") is not True:
                raise ValueError("missing native mirror or pattern")
            extra.update(mirror_verified=True, pattern_verified=True)
    return dict(expressions=rows, edit_verified=True, **extra)


def _compound(data, plan):
    # Numeric wire format shared with Box774.cs. Names and formulas never reach NX.
    import compound69
    steps = plan["steps"]
    if any(step["op"] in compound69.PYTHON_OPS for step in steps):
        raise ValueError("native profile operations require Python")
    fields = [str(len(steps))]
    for step in steps:
        op = step["op"]
        if op in ("extrude", "revolve"):
            src = data["params"]
            if data["shape"] == "parametric":
                import parametric70
                src = parametric70.expand(src)
            profile = dict(src["steps"][0])
            del profile["op"]
            dims = _dimensions({"params": profile}, op)
            fields.extend(("6" if op == "extrude" else "7", "0", str(len(dims)), *dims))
            continue
        if op == "arc_extrude":
            mode = (None,"unite","subtract","intersect").index(step["mode"])
            fields.extend(("12",str(mode),*_dimensions({"params":step["params"]},op)))
            continue
        if op == "freeform":
            row = [11,0,*step["values"]]
        elif op == "prism":
            mode = (None,"unite","subtract","intersect").index(step["mode"])
            row = [10,mode,step["distance"],*step["axis"],len(step["points"])]
            row.extend(x for point in step["points"] for x in point)
        elif op in ("chamfer", "fillet"):
            edges = step["edges"]
            row = [8 if op == "chamfer" else 9, 0, step["size"], len(edges)]
            row.extend(x for edge in edges for x in edge)
        else:
            p = step["params"]
            kind = ("box", "cylinder", "cone", "sphere", "hole").index(op) + 1
            mode = 2 if op == "hole" else (None, "unite", "subtract", "intersect").index(step["mode"])
            row = [kind, mode, *p["center" if op == "sphere" else "origin"]]
            if op == "hole":
                row.extend((p["d"], p["h"], int(step["through"])))
            else:
                keys = {"box": ("l", "w", "h"), "cylinder": ("d", "h"),
                        "cone": ("d1", "d2", "h"), "sphere": ("d",)}
                row.extend(p[k] for k in keys[op])
                if op in ("cylinder", "cone"):
                    row.extend(shapes.ops.axis(p["dir"]))
        fields.extend(shapes.ops.length(v) for v in row)
    if len(",".join(fields)) > 24000:
        raise ValueError("C# compound exceeds Journal input limit")
    return tuple(fields)


def _dimensions(data, shape):
    if shape == "box":
        return shapes.dimensions(data)
    # recipe() has already checked the full shape, limits, spacing and placement.
    # Send only ordered decimal values to NX, never the raw request or expressions.
    p = data["params"]
    fields = {
        "sphere": ("d",),
        "cylinder": ("d", "h"),
        "cone": ("d1", "d2", "h"),
        "tube": ("od", "id", "h"),
        "flange": ("od", "id", "h", "pcd", "hole_d", "count"),
        "plate": ("l", "w", "h"),
        "vpulley": ("outer_d", "bore", "grooves", "angle", "depth", "pitch", "margin"),
        "keyed_pulley": ("pitch_d", "bore", "grooves", "angle", "hub_d", "hub_w", "key_w", "key_h"),
    }
    if shape == "native_edit":
        kind, final = edit703.validate(shapes.recipe, p)
        if kind not in NATIVE:
            raise ValueError("unsupported C# edit kind")
        return _dimensions({"params": final}, kind)
    if shape in NATIVE:
        plate = ("length", "width", "height", "pitch", "margin", "d")
        fields.update(native_sketch=plate[:3], native_pattern=plate, native_nodes=plate)
        import native702
        import bearing703
        fields.update(native_shaft=native702.SHAFT_NAMES, native_hub=native702.NAMES,
                      native_bearing=bearing703.NAMES)
    if shape == "extrude":
        # The vertex count disambiguates XY pairs from trailing XYD through holes.
        values = [p["distance"], p.get("offset", 0), int(p.get("reverse", False)), len(p["vertices"])]
        values.extend(v for vertex in p["vertices"] for v in vertex)
        values.extend(v for hole in p.get("holes", []) for v in hole)
    elif shape == "arc_extrude":
        values = [p["distance"], p.get("offset", 0), int(p.get("reverse", False)), *p["center"],
                  p["radius"], p["start_deg"], p["end_deg"], int(p["closure"] == "sector")]
    elif shape == "revolve":
        values = [p["angle"], int(p.get("reverse", False)), *p["axis_start"], *p["axis_end"], len(p["vertices"])]
        values.extend(v for vertex in p["vertices"] for v in vertex)
    elif shape == "array_plate":
        values = [p[k] for k in ("l", "w", "h", "rows", "cols", "pitch_x", "pitch_y", "hole_d", "chamfer")]
        values.append(p.get("corner_r", 0))
    elif shape == "shaft":
        values = [row[k] for row in p["segments"] for k in ("d", "l")]
    elif shape in fields:
        values = [p[k] for k in fields[shape]]
        if shape == "keyed_pulley" and "light_holes" in p:
            values.extend(p[k] for k in ("light_holes", "light_r", "light_d"))
        if shape == "plate":
            values.extend(value for hole in p["holes"] for value in hole)
    else:
        raise ValueError("unsupported C# dimensions")
    return tuple(shapes.ops.length(value) for value in values)


def _prepare(data):
    if not isinstance(data, dict):
        raise ValueError("expected a solid request")
    shape = data.get("shape", "box")
    if not isinstance(shape, str) or shape not in SHAPES:
        raise ValueError("unsupported C# request")
    try:
        plan, _, volume = shapes.recipe(data)
        dims = _compound(data, plan) if shape in ("compound", "parametric") else _dimensions(data, shape)
    except (TypeError, KeyError, OverflowError) as exc:
        raise ValueError("invalid C# request") from exc
    return shape, dims, "model.prt" if plan else "block.prt", volume


def validate(data):
    """Check a normalized request without reading a job, starting NX or reserving output."""
    shape = _prepare(data)[0]
    runtime774.journal_for(data["params"]["kind"] if shape == "native_edit" else shape)


def run(exe, path, env, expected_digest):
    """Called by the pinned background worker. Never retry an uncertain NX run."""
    key = env.get("NXAK_BLOCK_JOB", "")
    home = Path(env["NXAK_JOB_HOME"]) if "NXAK_JOB_HOME" in env else Path.home()
    if (not re.fullmatch("[a-f0-9]{32}", key)
            or path != home / ".nxak-v2" / "jobs" / key
            or not path.is_absolute() or path.resolve(strict=True) != path
            or env.get("TEMP") != str(path / "temp")
            or env.get("NXAK_REQUEST_DIGEST") != expected_digest
            or nx_process.runner(exe.parent.parent) != exe):
        raise ValueError("unexpected C# job binding")
    request = path / "request.json"
    data = shapes.read_json(request)
    if shapes.digest(data) != expected_digest:
        raise ValueError("changed C# request")
    shape, dims, filename, expected_volume = _prepare(data)
    editing = shape == "native_edit"
    kind = data["params"]["kind"] if editing else shape
    journal = runtime774.journal_for(kind)
    proof, artifact, receipt = (path / name for name in ("csharp.json", filename, "saved.json"))
    if any(os.path.lexists(item) for item in (proof, artifact, receipt)):
        raise ValueError("expected a fresh solid job")
    child = dict(env, NXAK_SHAPE=shape, NXAK_BOX_DIR=str(path), NXAK_BOX_MM=",".join(dims))
    if editing:
        from background import artifact as file_digest
        params = data["params"]
        if file_digest(path, "editing.prt") != params["source_sha256"]:
            raise ValueError("changed editing copy")
        child.update(NXAK_EDIT_KIND=kind, NXAK_EDIT_SHA=params["source_sha256"],
                     NXAK_BASE_MM=",".join(_dimensions({"params": params["base"]}, kind)))
    nx_process.run_checked([str(exe), str(journal)], cwd=path, env=child,
                           stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                           stderr=subprocess.DEVNULL, timeout=600, check=True)
    report = shapes.read_json(proof)
    if editing:
        artifact = path / "editing.prt"
    if (report.get("digest") != expected_digest or report.get("reopened") is not True
            or shapes.digest(shapes.read_json(request)) != expected_digest
            or artifact.is_symlink() or not artifact.is_file()
            or artifact.stat().st_nlink != 1 or artifact.stat().st_size == 0):
        raise ValueError("invalid C# solid result")
    volume = report["volume_mm3"]
    shapes.verify_volume(volume, expected_volume)
    saved = dict(request=data, volume_mm3=volume, reopened=True, channel="csharp")
    saved.update(native_proof(data, report, file_digest(path, artifact.name) if editing else None))
    with receipt.open("x", encoding="utf8") as stream:
        json.dump(saved, stream, allow_nan=False)
    return saved
