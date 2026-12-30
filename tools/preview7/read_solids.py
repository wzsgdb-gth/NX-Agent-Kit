"""Fixed NX journal. Read a single local test copy, never save it."""
import hashlib
import json
import os
from pathlib import Path
import sys


def main():
    import NXOpen
    import NXOpen.UF
    folder = Path(__file__).resolve().parent
    sys.path.insert(0, str(folder))
    import measure_journal
    import solid_probe

    source = folder / "input.prt"
    digest = hashlib.sha256()
    with source.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1048576), b""):
            digest.update(chunk)
    if digest.hexdigest() != os.environ["NXAK_PRT_HASH"]:
        raise ValueError("different source")
    parts = NXOpen.Session.GetSession().Parts
    if parts.Work is not None or parts.Display is not None:
        raise ValueError("fresh session required")
    policy = measure_journal.no_components_value(
        NXOpen.LoadOptions.LoadComponents, os.environ["NXAK_LOAD_ENUM"])
    parts.LoadOptions.ComponentsToLoad = policy
    if parts.LoadOptions.ComponentsToLoad != policy:
        raise ValueError("cannot isolate components")
    part, status = parts.OpenDisplay(str(source))
    try:
        if status.NumberUnloadedParts:
            raise ValueError("incomplete load")
    finally:
        status.Dispose()
    if (part is None or part != parts.Work or part != parts.Display
            or Path(part.FullPath).resolve() != source
            or part.ComponentAssembly.RootComponent is not None
            or part.PartUnits != NXOpen.BasePart.Units.Millimeters):
        raise ValueError("requires a single metric part")
    uf = NXOpen.UF.UFSession.GetUFSession()
    report = {"v2": solid_probe.probe(part, uf)}
    if os.environ.get("NXAK_VERIFY_SHAPE") == "1":
        import shape_probe
        report["geometry"] = shape_probe.geometry(part, uf)
    if os.environ["NXAK_COMPARE_V1"] == "1":
        import reference_probe
        report["v1"] = reference_probe.probe(part, uf)
    with (folder / "result.json").open("x", encoding="utf8") as stream:
        json.dump(report, stream, allow_nan=False)


if __name__ == "__main__":
    main()
