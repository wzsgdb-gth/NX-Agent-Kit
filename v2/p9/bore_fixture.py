"""Explicit isolated NX 1872 acceptance fixture. No save, no existing work part."""
import importlib.util
import json
import math
import os
from pathlib import Path
import uuid


def load(name, source):
    spec = importlib.util.spec_from_file_location(name, str(source))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def main():
    import NXOpen
    import NXOpen.Features
    import NXOpen.UF

    session = NXOpen.Session.GetSession()
    if (os.environ.get("NXAK_BORE_FIXTURE") != "isolated" or
            session.Parts.Work is not None or session.Parts.Display is not None):
        raise ValueError("Use a fresh batch session only")
    here = Path(__file__).resolve().parent
    ops = load("ops", here.parent / "solid_ops.py")
    topology = load("extractor", here / "topology_journal.py")
    part = session.Parts.NewDisplay(str(Path.cwd() / (uuid.uuid4().hex + ".prt")),
                                    NXOpen.Part.Units.Millimeters)
    uf = NXOpen.UF.UFSession.GetUFSession()
    ops.create(NXOpen, part, "box", dict(origin=[0., 0., 0.], l=100, w=60, h=20))
    for x, diameter, depth in [(15, 8, 22), (38, 8, 12), (62, 8, 22),
                               (62, 16, 5), (85, 8, 22)]:
        report = ops.inspect(NXOpen, session, "nx_measure")
        ops.apply(NXOpen, session, dict(op="solid", kind="hole", snapshot=report["snapshot"],
                  params=dict(x=x, y=30, d=diameter, depth=depth, offset=0.,
                              target=report["bodies"][0]["id"])))
    target, = list(part.Bodies)
    ops.create(NXOpen, part, "cone", dict(origin=[85., 30., 18.], dir=[0., 0., 1.],
                                          d1=8, d2=14, h=3))
    cutter, = [b for b in part.Bodies if b.Tag != target.Tag]
    ops.combine(NXOpen, part, target, cutter, "subtract")
    body, = list(part.Bodies)
    volume = ops.measure(uf, body)["volume_mm3"]
    expected = 120000 - math.pi * (16 * 72 + 48 * 5 + 2 * (16 + 24 + 36) / 3 - 32)
    if not math.isclose(volume, expected, abs_tol=.001):
        raise ValueError("Unexpected fixture volume")
    data = topology.extract(NXOpen, uf, body)
    with (Path.cwd() / "fixture.json").open("x", encoding="utf8") as out:
        json.dump(dict(snapshot=data, volume_mm3=volume), out, allow_nan=False)


if __name__ == "__main__":
    main()
