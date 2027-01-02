"""One new isolated metric solid, with no script or destination supplied by MCP."""

import importlib.util
import json
import os
import re
from pathlib import Path


def geometry():
    source = Path(__file__).resolve().with_name("background_shapes.py")
    spec = importlib.util.spec_from_file_location(
        "nxak2_background_shapes", str(source)
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def recheck(nx, session, path, output, shapes, job, digest):
    import hashlib
    if (session.Parts.Work is not None or output.is_symlink()
            or not output.is_file() or output.stat().st_nlink != 1):
        raise ValueError("expected isolated result")
    sha = hashlib.sha256()
    with output.open("rb") as stream:
        for block in iter(lambda: stream.read(1048576), b""):
            sha.update(block)
    if sha.hexdigest() != digest:
        raise ValueError("artifact changed")
    part, status = session.Parts.OpenDisplay(str(output))
    try:
        if (status.NumberUnloadedParts or part.FullPath.lower() != str(output).lower()
                or part.ComponentAssembly.RootComponent):
            raise ValueError("unexpected result")
    finally:
        status.Dispose()
    if job is None:
        if (part.Tag != session.Parts.Work.Tag or part.Tag != session.Parts.Display.Tag
                or part.PartUnits != nx.BasePart.Units.Millimeters):
            raise ValueError("expected active metric block")
        body, = list(part.Bodies)
        if not body.IsSolidBody:
            raise ValueError("expected solid block")
        evidence = shapes.ops.measure(nx.UF.UFSession.GetUFSession(), body)
        evidence.pop("id", None)
        with (path / "reopened.json").open("x", encoding="utf8") as stream:
            json.dump(dict(sha256=digest, request_digest=os.environ["NXAK_REQUEST_DIGEST"],
                           block=evidence), stream, allow_nan=False)
        return
    import compound69
    if job["op"] in ("surface_patch", "surface_thicken", "surface_trim", "surface_sew"):
        module = {"surface_patch":"surface776", "surface_thicken":"thicken776", "surface_trim":"trim776", "surface_sew":"sew776"}[job["op"]]
        report = shapes._load(module).verify(nx, session, job["params"])
        with (path / "reopened.json").open("x", encoding="utf8") as stream:
            json.dump(dict(sha256=digest, request_digest=os.environ["NXAK_REQUEST_DIGEST"],
                           surface=report), stream, allow_nan=False)
        return
    body, = compound69._active(nx, session, part.Tag, 1)
    measurement = compound69.measure_body(shapes.ops, nx.UF.UFSession.GetUFSession(), body, job)
    verified = []
    thread = sketch = None
    for i, step in enumerate(job["steps"], 1):
        if step["op"] in compound69.NATIVE_OPS:
            module = compound69._native(step["op"], step["params"])
            if step["op"] in compound69.BASE_OPS:
                proof = module.verify(nx, session, step["params"], check_volume=len(job["steps"]) == 1)
                if step["op"] == "constrained_profile":
                    sketch = dict(dof=proof["degrees_of_freedom"], dimensions=len(proof["dimensions"]),
                                  prism_checked=proof["prism_checked"])
            else:
                proof = module.verify(nx, session, step["params"])
            if proof.get("verified") is not True:
                raise ValueError("missing native evidence")
            if step["op"] == "detailed_thread":
                thread = {name: proof[name] for name in
                          ("backend", "measured_pitch_mm", "quarter_turn_mm", "roots_checked")}
            verified.append(i)
    with (path / "reopened.json").open("x", encoding="utf8") as stream:
        json.dump(dict(sha256=digest, request_digest=os.environ["NXAK_REQUEST_DIGEST"],
                       verified=verified, thread=thread, sketch=sketch, volume_mm3=measurement["volume_mm3"]), stream, allow_nan=False)


def build(nx, session, key):
    if not re.fullmatch("[a-f0-9]{32}", key):
        raise ValueError("invalid job")
    path = Path(os.environ.get("NXAK_JOB_HOME", str(Path.home()))) / ".nxak-v2" / "jobs" / key
    if path.resolve() != path.absolute():
        raise ValueError("redirected job folder")
    shapes = geometry()
    data = shapes.read_json(path / "request.json")
    expected = os.environ.get("NXAK_REQUEST_DIGEST")
    if expected and shapes.digest(data) != expected:
        raise ValueError("request changed")
    job, _, _ = shapes.recipe(data)
    output = path / ("block.prt" if job is None else "model.prt")
    if os.environ.get("NXAK_REVERIFY776"):
        if not expected or (job and job["op"] not in ("compound", "surface_patch", "surface_thicken", "surface_trim", "surface_sew")):
            raise ValueError("expected pinned compound request")
        return recheck(nx, session, path, output, shapes, job, os.environ["NXAK_REVERIFY776"])
    if (
        output.is_symlink()
        or output.exists()
        or (path / "saved.json").exists()
        or (path / "saved.json").is_symlink()
        or session.Parts.Work is not None
    ):
        raise ValueError("expected a new isolated job")
    if data.get("shape") in ("native_edit", "face_offset", "heal_hole"):
        phase = os.environ["NXAK_EDIT_PHASE"]
        volume = shapes._load("edit703").run(nx, session, path, shapes, data, phase,
                                             os.environ["NXAK_EDIT_SHA"])
        if phase == "verify":
            with (path / "saved.json").open("x", encoding="utf8") as f:
                if data["shape"] in ("face_offset", "heal_hole"):
                    field = "heal" if data["shape"] == "heal_hole" else "offset"
                    json.dump(dict(request=data, volume_mm3=volume["volume_mm3"],
                                   edited_sha256=os.environ["NXAK_EDIT_SHA"], **{field:volume}), f, allow_nan=False)
                else:
                    json.dump({"request": data, "volume_mm3": volume}, f, allow_nan=False)
        return
    part = session.Parts.NewDisplay(str(output), nx.Part.Units.Millimeters)
    receipt = {"request": data}
    sheet = bool(job and job["op"] == "surface_patch")
    thick = bool(job and job["op"] == "surface_thicken")
    trimmed = bool(job and job["op"] == "surface_trim")
    if job and job["op"] == "surface_sew":
        if session.Parts.Work.Tag != part.Tag:
            raise RuntimeError("different sew work part")
        receipt["surface"] = shapes._load("sew776").apply(nx, session, job["params"])
        receipt["volume_mm3"] = receipt["surface"]["volume_mm3"]
    elif trimmed:
        if session.Parts.Work.Tag != part.Tag:
            raise RuntimeError("different trim work part")
        shapes._load("surface776").apply(nx, session, job["params"]["surface"])
        receipt["surface"] = shapes._load("trim776").apply(nx, session, job["params"])
    elif thick:
        if session.Parts.Work.Tag != part.Tag:
            raise RuntimeError("different thicken work part")
        shapes._load("surface776").apply(nx, session, job["params"]["surface"])
        receipt["surface"] = shapes._load("thicken776").apply(nx, session, job["params"])
        receipt["volume_mm3"] = receipt["surface"]["volume_mm3"]
    elif sheet:
        if session.Parts.Work.Tag != part.Tag:
            raise RuntimeError("different sheet work part")
        receipt["surface"] = shapes._load("surface776").apply(nx, session, job["params"])
    elif job is None:
        if (part.Tag != session.Parts.Work.Tag or part.Tag != session.Parts.Display.Tag
                or part.PartUnits != nx.BasePart.Units.Millimeters):
            raise ValueError("expected active metric block")
        shapes.ops.create(nx, part, "box", dict(data, origin=[0.0, 0.0, 0.0]))
        if expected:
            body, = list(part.Bodies)
            receipt["volume_mm3"] = shapes.ops.measure(nx.UF.UFSession.GetUFSession(), body)["volume_mm3"]
    else:
        if session.Parts.Work.Tag != part.Tag:
            raise RuntimeError("different work part")
        try:
            receipt["volume_mm3"] = shapes.execute(nx, session, data)
        except Exception as exc:
            if job["op"] == "compound":
                step = getattr(exc, "step_index", None)
                failure = {"step": step if type(step) is int and 1 <= step <= 128 else None,
                           "error": type(exc.__cause__ or exc).__name__}
                with (path / "geometry_failure.json").open("x", encoding="utf8") as stream:
                    json.dump(failure, stream)
            raise
    bodies = list(part.Bodies)
    if trimmed:
        if len(bodies) != 2 or not all(b.IsSheetBody for b in bodies) or sum(bool(b.IsBlanked) for b in bodies) != 1:
            raise RuntimeError("expected a visible subpatch and hidden source")
    elif thick:
        if (len(bodies) != 2 or sum(1 for b in bodies if b.IsSolidBody) != 1
                or sum(1 for b in bodies if b.IsSheetBody and b.IsBlanked) != 1):
            raise RuntimeError("expected one solid and its hidden source")
    elif len(bodies) != 1 or bool(bodies[0].IsSolidBody) == sheet:
        raise RuntimeError("invalid body type or count")
    result = part.Save(
        nx.BasePart.SaveComponents.FalseValue, nx.BasePart.CloseAfterSave.FalseValue
    )
    try:
        if result.NumberUnsavedParts:
            raise RuntimeError("save failed")
    finally:
        result.Dispose()
    with (path / "saved.json").open("x", encoding="utf8") as f:
        json.dump(receipt, f, allow_nan=False)


def main():
    import NXOpen
    import NXOpen.Features
    import NXOpen.UF

    import sys
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    try:
        build(NXOpen, NXOpen.Session.GetSession(), os.environ["NXAK_BLOCK_JOB"])
    finally:
        sys.path.pop(0)


if __name__ == "__main__":
    main()
