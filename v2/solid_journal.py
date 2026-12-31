"""NX Python 3.7 journal. Open only the staged metric part and never save it."""
import hashlib
import json
import os
from pathlib import Path
import sys


def _check_input(source, expected):
    if source.resolve(strict=True) != source or not source.is_file() or source.stat().st_nlink != 1:
        raise ValueError("unsafe inspection copy")
    digest = hashlib.sha256()
    with source.open("rb") as stream:
        for block in iter(lambda: stream.read(1048576), b""):
            digest.update(block)
    if digest.hexdigest() != expected:
        raise ValueError("different inspection copy")


def _open(parts, source, policy, millimeters):
    if parts.Work is not None or parts.Display is not None:
        raise ValueError("fresh session required")
    parts.LoadOptions.ComponentsToLoad = policy
    if parts.LoadOptions.ComponentsToLoad != policy:
        raise ValueError("cannot isolate component loading")
    part, status = parts.OpenDisplay(str(source))
    try:
        if status.NumberUnloadedParts:
            raise ValueError("incomplete open")
    finally:
        status.Dispose()
    if (part is None or part != parts.Display or part != parts.Work
            or part.PartUnits != millimeters or part.ComponentAssembly.RootComponent is not None
            or Path(part.FullPath).resolve(strict=True) != source):
        raise ValueError("expected a single metric part")
    return part


def _inspect(part, uf, report):
    """Attach V1-compatible unrounded UF values by session tag, never by order."""
    pending = {row["tag"]: row for row in report["bodies"]}
    if len(pending) != report["count"]:
        raise ValueError("ambiguous solid tags")
    for body in part.Bodies:
        row = pending.pop(str(body.Tag), None)
        if row is None or not body.IsSolidBody:
            raise ValueError("unexpected body")
        box = list(uf.ModlGeneral.AskBoundingBox(body.Tag))
        values = uf.Modeling.AskMassProps3d([body.Tag], 1, 1, 3, 1.0, 1, [0.0] * 11)[0]
        row.update(bbox_mm=box, uf_volume_mm3=float(values[1]) * 1000.0,
                   uf_area_mm2=float(values[0]) * 100.0)
    if pending:
        raise ValueError("missing body")


def main():
    import NXOpen
    import NXOpen.UF

    folder = Path(__file__).resolve().parent
    sys.path.insert(0, str(folder))
    import measure_journal
    import solid_probe

    source = folder / "input.prt"
    _check_input(source, os.environ["NXAK_PRT_HASH"])
    policy = measure_journal.no_components_value(
        NXOpen.LoadOptions.LoadComponents, os.environ["NXAK_LOAD_ENUM"])
    part = _open(NXOpen.Session.GetSession().Parts, source, policy, NXOpen.BasePart.Units.Millimeters)
    uf = NXOpen.UF.UFSession.GetUFSession()
    report = solid_probe.probe(part, uf)
    if os.environ.get("NXAK_INSPECTION") == "1":
        _inspect(part, uf, report)
    with (folder / "result.json").open("x", encoding="utf8") as stream:
        json.dump(report, stream, allow_nan=False)


if __name__ == "__main__":
    main()
