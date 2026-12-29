"""Explicit, single-use NX test part operation. Never called by the read bridge."""

import json
import math
from pathlib import Path


def pending():
    return Path.home() / ".nxak-v2" / "pending-box.json"


def dimensions(data):
    if not isinstance(data, dict) or set(data) != {"l", "w", "h"}:
        raise ValueError("expected exactly l, w, h")
    values = [data[k] for k in ("l", "w", "h")]
    if any(
        type(v) not in (int, float) or not 0.001 <= v <= 100000 or not math.isfinite(v)
        for v in values
    ):
        raise ValueError("invalid dimensions in mm")
    return tuple(format(v, ".12f").rstrip("0").rstrip(".") for v in values)


def prepare_box(l: float, w: float, h: float) -> dict:
    data = {"l": l, "w": w, "h": h}
    dimensions(data)
    path = pending()
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    with path.open("x", encoding="utf8") as f:
        json.dump(data, f)
    return {
        "state": "pending_manual_review",
        "dimensions_mm": data,
        "model_modified": False,
    }


def apply_box(nx, session, path, approve):
    part = session.Parts.Work
    if (
        part is None
        or part.PartUnits != nx.BasePart.Units.Millimeters
        or any(True for _ in part.Bodies)
    ):
        raise ValueError("select a metric test part without bodies")
    if path.stat().st_size > 1024:
        raise ValueError("invalid request")
    lengths = dimensions(json.loads(path.read_text(encoding="utf8")))
    path.unlink()
    if not approve(lengths):
        return False
    if session.Parts.Work.Tag != part.Tag or any(True for _ in part.Bodies):
        raise RuntimeError("work part changed")
    mark = session.SetUndoMark(nx.Session.MarkVisibility.Visible, "NXAK test block")
    try:
        builder = part.Features.CreateBlockFeatureBuilder(nx.Features.Feature.Null)
        try:
            builder.SetOriginAndLengths(nx.Point3d(0.0, 0.0, 0.0), *lengths)
            builder.CommitFeature()
        finally:
            builder.Destroy()
        if sum(1 for _ in part.Bodies) != 1:
            raise RuntimeError("expected one body")
    except Exception:
        session.UndoToMark(mark, None)
        raise
    return True


def main():
    import NXOpen
    import NXOpen.Features

    def confirm(values):
        return (
            NXOpen.UI.GetUI().NXMessageBox.Show(
                "NXAK V2",
                NXOpen.NXMessageBox.DialogType.Question,
                "Create a test block at origin in the current work part?\n"
                + " x ".join(values)
                + " mm",
            )
            == 1
        )

    apply_box(NXOpen, NXOpen.Session.GetSession(), pending(), confirm)


if __name__ == "__main__":
    main()
