"""NX embedded Python 3.7+. Measure the fixed local copy without saving."""
import hashlib
import json
import math
import os
from pathlib import Path


def geometry(nx, uf, part, *, flange=False):
    if part.ComponentAssembly.RootComponent is not None:
        raise ValueError("assembly not supported")
    if part.PartUnits == nx.BasePart.Units.Millimeters:
        unit = "mm"
    elif part.PartUnits == nx.BasePart.Units.Inches:
        unit = "in"
    else:
        raise ValueError("unknown part units")
    if flange and unit != "mm":
        raise ValueError("expected metric part")
    solid = None
    bounds = None
    solids = 0
    for index, body in enumerate(part.Bodies):
        if index >= 10000:
            raise ValueError("too many bodies")
        if flange and (index or not body.IsSolidBody):
            raise ValueError("expected one body, a solid")
        if not body.IsSolidBody:
            continue
        box = list(uf.ModlGeneral.AskBoundingBox(body.Tag))
        if (len(box) != 6 or any(not math.isfinite(v) for v in box)
                or any(box[i] >= box[i+3] for i in range(3))):
            raise ValueError("invalid body bounds")
        solid = body
        solids += 1
        if bounds is None:
            bounds = box
        else:
            for i in range(3):
                bounds[i] = min(bounds[i], box[i])
                bounds[i+3] = max(bounds[i+3], box[i+3])
    result = {"units": unit, "solid_count": solids, "bounds": bounds}
    if flange:
        if solid is None:
            raise ValueError("no flange solid")
        # UF mass properties in unit system 3 use cubic centimetres.
        values = uf.Modeling.AskMassProps3d(
            [solid.Tag], 1, 1, 3, 1.0, 1, [0.9999] + [0.0] * 10
        )[0]
        volume = values[1] * 1000.0
        faces = len(solid.GetFaces())
        if not math.isfinite(volume) or volume <= 0 or faces < 1:
            raise ValueError("invalid solid properties")
        result.update(volume_mm3=volume, face_count=faces)
    return result


def no_components_value(options, mapping):
    for name in ("None", "NoneOption", "NoneValue", "None_"):
        if hasattr(options, name):
            return getattr(options, name)
    values = [int(n) for n in mapping.split(",")]
    if len(values) != 5 or len(set(values)) != 5:
        raise ValueError("unknown component loading policy")
    for n, name in zip(values[1:], ("All", "LastSet", "LastFilter", "SpecifyFilter")):
        if options.ValueOf(n) != getattr(options, name):
            raise ValueError("different enum layouts")
    return options.ValueOf(values[0])


def main():
    import NXOpen
    import NXOpen.UF

    folder = Path(__file__).resolve().parent
    source = folder / "input.prt"
    if source.resolve() != source or not source.is_file() or source.stat().st_nlink != 1:
        raise ValueError("expected local inspection copy")
    digest = hashlib.sha256()
    with source.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1048576), b""):
            digest.update(chunk)
    if digest.hexdigest() != os.environ["NXAK_MEASURE_DIGEST"]:
        raise ValueError("inspection copy changed")
    parts = NXOpen.Session.GetSession().Parts
    if parts.Work is not None or parts.Display is not None:
        raise ValueError("fresh NX session required")
    # Avoid loading component files even if a supplied PRT turns out to be an assembly.
    options = NXOpen.LoadOptions.LoadComponents
    no_components = no_components_value(options, os.environ.get("NXAK_LOAD_ENUM", ""))
    parts.LoadOptions.ComponentsToLoad = no_components
    if parts.LoadOptions.ComponentsToLoad != no_components:
        raise ValueError("cannot isolate component loading")
    part, status = parts.OpenDisplay(str(source))
    try:
        if status.NumberUnloadedParts:
            raise ValueError("incomplete part load")
    finally:
        status.Dispose()
    if (part is None or part != parts.Work or part != parts.Display
            or Path(part.FullPath).resolve() != source):
        raise ValueError("wrong work part")
    mode = os.environ.get("NXAK_MEASURE_MODE", "bounds")
    if mode not in ("bounds", "flange"):
        raise ValueError("unsupported inspection mode")
    result = geometry(NXOpen, NXOpen.UF.UFSession.GetUFSession(), part, flange=mode == "flange")
    with (folder / "result.json").open("x", encoding="utf8") as out:
        json.dump(result, out, allow_nan=False)


if __name__ == "__main__":
    main()
