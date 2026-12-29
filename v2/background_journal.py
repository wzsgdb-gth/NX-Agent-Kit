"""One new isolated metric block, with no script or destination supplied by MCP."""

import json
import os
import re
from pathlib import Path


def build(nx, session, key):
    if not re.fullmatch("[a-f0-9]{32}", key):
        raise ValueError("invalid job")
    path = Path.home() / ".nxak-v2" / "jobs" / key
    output = path / "block.prt"
    if (
        path.resolve() != path.absolute()
        or output.is_symlink()
        or output.exists()
        or session.Parts.Work is not None
    ):
        raise ValueError("expected a new isolated job")
    data = json.loads((path / "request.json").read_text(encoding="utf8"))
    if set(data) != {"l", "w", "h"} or any(
        type(v) not in (int, float) or not 0.001 <= v <= 100000 for v in data.values()
    ):
        raise ValueError("invalid dimensions")
    part = session.Parts.NewDisplay(str(output), nx.Part.Units.Millimeters)
    b = part.Features.CreateBlockFeatureBuilder(nx.Features.Feature.Null)
    try:
        b.SetOriginAndLengths(
            nx.Point3d(0.0, 0.0, 0.0),
            *(format(data[k], ".12f") for k in ("l", "w", "h")),
        )
        b.CommitFeature()
    finally:
        b.Destroy()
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
        json.dump(data, f)


def main():
    import NXOpen
    import NXOpen.Features

    build(NXOpen, NXOpen.Session.GetSession(), os.environ["NXAK_BLOCK_JOB"])


if __name__ == "__main__":
    main()
