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
    if (
        output.is_symlink()
        or output.exists()
        or (path / "saved.json").exists()
        or (path / "saved.json").is_symlink()
        or session.Parts.Work is not None
    ):
        raise ValueError("expected a new isolated job")
    if data.get("shape") == "native_edit":
        phase = os.environ["NXAK_EDIT_PHASE"]
        volume = shapes._load("edit703").run(nx, session, path, shapes, data, phase,
                                             os.environ["NXAK_EDIT_SHA"])
        if phase == "verify":
            with (path / "saved.json").open("x", encoding="utf8") as f:
                json.dump({"request": data, "volume_mm3": volume}, f, allow_nan=False)
        return
    part = session.Parts.NewDisplay(str(output), nx.Part.Units.Millimeters)
    receipt = {"request": data}
    if job is None:
        shapes.ops.create(nx, part, "box", dict(data, origin=[0.0, 0.0, 0.0]))
    else:
        if session.Parts.Work.Tag != part.Tag:
            raise RuntimeError("different work part")
        try:
            receipt["volume_mm3"] = shapes.execute(nx, session, data)
        except Exception as exc:
            if job["op"] == "compound":
                step = getattr(exc, "step_index", None)
                failure = {"step": step if type(step) is int and 1 <= step <= 64 else None,
                           "error": type(exc.__cause__ or exc).__name__}
                with (path / "geometry_failure.json").open("x", encoding="utf8") as stream:
                    json.dump(failure, stream)
            raise
    bodies = list(part.Bodies)
    if len(bodies) != 1 or not bodies[0].IsSolidBody:
        raise RuntimeError("invalid solid count")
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

    build(NXOpen, NXOpen.Session.GetSession(), os.environ["NXAK_BLOCK_JOB"])


if __name__ == "__main__":
    main()
