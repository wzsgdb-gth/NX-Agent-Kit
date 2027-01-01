"""Run one fixed C# solid Journal through the selected NX runner, independent of NX Python."""

import json
import os
from pathlib import Path
import re
import subprocess

import background_shapes as shapes
import nx_process
from runtime774 import CSHARP_SHAPES as SHAPES


NATIVE = ("native_hub", "native_shaft")


def native_proof(request, proof):
    if request.get("shape") not in NATIVE:
        return {}
    if proof.get("edit_verified") is not True:
        raise ValueError("missing native edit check")
    import native702
    rows = native702.checked_expressions(request["shape"], request["params"], proof.get("expressions"))
    return dict(expressions=rows, edit_verified=True)


def _compound(data, plan):
    # Numeric wire format shared with Box774.cs. Names and formulas never reach NX.
    steps = plan["steps"]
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
        if op in ("chamfer", "fillet"):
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
    }
    if shape in NATIVE:
        import native702
        fields.update(native_shaft=native702.SHAFT_NAMES, native_hub=native702.NAMES)
    if shape == "extrude":
        # The vertex count disambiguates XY pairs from trailing XYD through holes.
        values = [p["distance"], p.get("offset", 0), int(p.get("reverse", False)), len(p["vertices"])]
        values.extend(v for vertex in p["vertices"] for v in vertex)
        values.extend(v for hole in p.get("holes", []) for v in hole)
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
    _prepare(data)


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
    journal = Path(__file__).resolve().with_name("Native774.cs" if shape in NATIVE else "Box774.cs")
    if journal.is_symlink() or not journal.is_file() or journal.stat().st_nlink != 1:
        raise ValueError("missing or redirected C# journal")
    proof, artifact, receipt = (path / name for name in ("csharp.json", filename, "saved.json"))
    if any(os.path.lexists(item) for item in (proof, artifact, receipt)):
        raise ValueError("expected a fresh solid job")
    child = dict(env, NXAK_SHAPE=shape, NXAK_BOX_DIR=str(path), NXAK_BOX_MM=",".join(dims))
    nx_process.run_checked([str(exe), str(journal)], cwd=path, env=child,
                           stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                           stderr=subprocess.DEVNULL, timeout=600, check=True)
    report = shapes.read_json(proof)
    if (report.get("digest") != expected_digest or report.get("reopened") is not True
            or shapes.digest(shapes.read_json(request)) != expected_digest
            or artifact.is_symlink() or not artifact.is_file()
            or artifact.stat().st_nlink != 1 or artifact.stat().st_size == 0):
        raise ValueError("invalid C# solid result")
    volume = report["volume_mm3"]
    shapes.verify_volume(volume, expected_volume)
    saved = dict(request=data, volume_mm3=volume, reopened=True, channel="csharp")
    saved.update(native_proof(data, report))
    with receipt.open("x", encoding="utf8") as stream:
        json.dump(saved, stream, allow_nan=False)
    return saved
