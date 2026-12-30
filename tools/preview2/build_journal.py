"""NX Python 3.7+ worker for a single explicitly approved, new-part flange or stepped shaft."""
import hashlib
import json
import math
import os
from pathlib import Path
import sys


def request(folder, digest):
    path = folder / "request.json"
    if path.resolve() != path or not path.is_file() or path.stat().st_nlink != 1:
        raise ValueError("invalid request file")
    with path.open("rb") as stream:
        raw = stream.read(16385)
    if not 0 < len(raw) <= 16384 or hashlib.sha256(raw).hexdigest() != digest:
        raise ValueError("request digest mismatch")
    return raw


def fresh(output, receipt):
    # Include broken links. This job may never replace any previous result.
    if os.path.lexists(str(output)) or os.path.lexists(str(receipt)):
        raise ValueError("expected fresh output and receipt")


def construct(nx, part, ops, sequence, *, shaft=False):
    operation = "unite" if shaft else "subtract"
    direction = [1.0, 0.0, 0.0] if shaft else [0.0, 0.0, 1.0]
    if list(part.Bodies):
        raise RuntimeError("expected an empty test part")
    for index, step in enumerate(sequence):
        if step["op"] != ("create" if index == 0 else operation):
            raise ValueError("unexpected solid operation")
        before = ops.bodies(part)
        ops.create(nx, part, "cylinder", {
            "origin": step["origin_mm"], "dir": direction,
            "d": step["diameter_mm"], "h": step["height_mm"],
        })
        after = ops.bodies(part)
        if len(after) != len(before) + 1 or not before.keys() < after.keys():
            raise RuntimeError("expected exactly one new cylinder")
        if index:
            target, = before.values()
            key, = after.keys() - before.keys()
            ops.combine(nx, part, target, after[key], operation)
        bodies = list(part.Bodies)
        if len(bodies) != 1 or not bodies[0].IsSolidBody:
            raise RuntimeError("expected a single solid after each step")


def build(nx, session, folder, digest, plan, flange_steps, ops):
    output, receipt = folder / "model.prt", folder / "saved.json"
    fresh(output, receipt)
    validated = plan.evaluate(request(folder, digest))
    if validated["status"] != "validated":
        raise ValueError("rejected solid plan")
    normalized = validated["plan"]
    shaft = normalized["operation"] == "shaft"
    if shaft:
        import shaft_spec
        sequence = shaft_spec.steps(normalized["params"])
    elif normalized["operation"] == "flange":
        sequence = flange_steps.steps(normalized["params"])
    else:
        raise ValueError("unsupported solid plan")
    parts = session.Parts
    if parts.Work is not None or parts.Display is not None:
        raise ValueError("fresh session required")
    part = parts.NewDisplay(str(output), nx.Part.Units.Millimeters)

    def check_target():
        if (part.Tag != parts.Work.Tag or part.Tag != parts.Display.Tag
                or part.PartUnits != nx.BasePart.Units.Millimeters
                or Path(part.FullPath).resolve() != output):
            raise RuntimeError("unexpected target")

    check_target()
    construct(nx, part, ops, sequence, shaft=shaft)
    body, = list(part.Bodies)
    actual = ops.measure(nx.UF.UFSession.GetUFSession(), body)["volume_mm3"]
    if not math.isclose(actual, normalized["expected"]["volume_mm3"], rel_tol=0.001):
        raise RuntimeError("unexpected solid volume")
    check_target()
    request(folder, digest)
    fresh(output, receipt)
    status = part.Save(nx.BasePart.SaveComponents.FalseValue, nx.BasePart.CloseAfterSave.FalseValue)
    try:
        if status.NumberUnsavedParts:
            raise RuntimeError("save incomplete")
    finally:
        status.Dispose()
    if (not output.is_file() or output.resolve() != output
            or output.stat().st_nlink != 1 or not output.stat().st_size):
        raise RuntimeError("missing saved part")
    request(folder, digest)
    with receipt.open("x", encoding="ascii") as stream:
        json.dump({"digest": digest, "volume_mm3": actual}, stream, allow_nan=False)


def main():
    import NXOpen
    import NXOpen.Features
    import NXOpen.UF

    folder = Path(__file__).resolve().parent
    sys.dont_write_bytecode = True
    sys.path.insert(0, str(folder))
    import plan
    import flange_steps
    import solid_ops

    build(NXOpen, NXOpen.Session.GetSession(), folder, os.environ["NXAK_BUILD_DIGEST"],
          plan, flange_steps, solid_ops)


if __name__ == "__main__":
    main()
