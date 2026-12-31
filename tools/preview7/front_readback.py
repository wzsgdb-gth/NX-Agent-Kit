"""NX 3.7 read-only Journal for D/E fixtures. No part names in local evidence."""
import importlib.util
import json
import os
from pathlib import Path
import time
import uuid


def module(name):
    path = Path(__file__).resolve().with_name(name + ".py")
    spec = importlib.util.spec_from_file_location("nxak_" + name, str(path))
    item = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(item)
    return item


def current(parts, metric):
    p = parts.Work
    if (p is None or parts.Display is None or p.Tag != parts.Display.Tag
            or p.PartUnits != metric or p.ComponentAssembly.RootComponent is not None):
        raise ValueError("display a single metric fixture")
    return p


def classify(geometry, body):
    # Identify a possible stage from topology, then verify all geometry.
    count = len(geometry["cylinders"])
    if geometry["planes"] == 3:
        stage = "shaft"
    elif 2 <= count <= 6:
        stage = "flange" if count == 6 else "ring_" + str(count - 2)
    else:
        raise ValueError("unexpected wall count")
    module("shape_checks").verify(stage, geometry, body)
    return stage


def capture(nx, session):
    metric = nx.BasePart.Units.Millimeters
    part = current(session.Parts, metric)
    tag = part.Tag
    uf = nx.UF.UFSession.GetUFSession()
    row = dict(protocol="nxak.front-readback/1", pid=os.getpid(),
               part=str(tag), tick=time.monotonic_ns(), features=len(list(part.Features)))
    bodies = list(part.Bodies)
    if not bodies:
        row.update(stage="no_bodies", solids=0)
    else:
        if len(bodies) != 1 or not bodies[0].IsSolidBody:
            raise ValueError("expected a single solid")
        geom = module("shape_probe").geometry(part, uf)
        body, = module("solid_probe").probe(part, uf)["bodies"]
        if body["tag"] != str(bodies[0].Tag):
            raise ValueError("solid changed")
        stage = classify(geom, body)
        row.update(stage=stage, solids=1, geometry=geom,
                   body={k: body[k] for k in ("solid", "edges", "faces", "volume_mm3", "area_mm2")})
    if (current(session.Parts, metric).Tag != tag
            or [b.Tag for b in part.Bodies] != [b.Tag for b in bodies]
            or len(list(part.Features)) != row["features"]):
        raise ValueError("work part changed")
    return row


def main():
    import NXOpen
    import NXOpen.UF
    session = NXOpen.Session.GetSession()
    row = capture(NXOpen, session)
    folder = Path.home() / ".nxak-v2" / "front-readback"
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / ("read-" + str(row["tick"]) + "-" + uuid.uuid4().hex + ".json")
    data = json.dumps(row, allow_nan=False, indent=2)
    with path.open("x", encoding="utf8") as stream:
        stream.write(data)
    window = session.ListingWindow
    window.Open()
    window.WriteLine("NXAK 07.5: " + row["stage"] + " / " + path.name)


if __name__ == "__main__":
    main()
