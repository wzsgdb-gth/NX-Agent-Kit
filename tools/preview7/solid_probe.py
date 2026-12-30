"""NX embedded Python 3.7. The opener must first verify a metric, non-assembly part."""
import math


def _one(part, uf, body, kg):
    # UF unit system 3 reports cm² and cm³. Its supplied density is irrelevant:
    # only the geometry is used here, never the UF mass.
    values = uf.Modeling.AskMassProps3d(
        [body.Tag], 1, 1, 3, 1.0, 1, [0.9999] + [0.0] * 10
    )[0]
    uf_area, uf_volume = values[0] * 100.0, values[1] * 1000.0
    props = part.MeasureManager.NewMassProperties([kg], 0.99, [body])
    try:
        area, volume, mass = props.Area, props.Volume, props.Mass
    finally:
        dispose = getattr(props, "Dispose", None)
        if dispose is not None:
            dispose()
    if (any(type(x) not in (int, float) or not math.isfinite(x)
            for x in (uf_area, uf_volume, area, volume, mass))
            or min(uf_area, uf_volume, area, volume) <= 0 or mass < 0):
        raise ValueError("invalid solid measurement")
    for check, measured in ((uf_area, area), (uf_volume, volume)):
        if not math.isclose(check, measured, rel_tol=1e-5, abs_tol=0.0005):
            raise ValueError("inconsistent solid measurement")
    return {
        "tag": str(body.Tag), "name": body.Name or "", "solid": True,
        "faces": len(list(body.GetFaces())), "edges": len(list(body.GetEdges())),
        "volume_mm3": round(volume, 3), "area_mm2": round(area, 3), "mass_kg": round(mass, 6),
    }


def probe(part, uf):
    """Measure all solids in native order. No writes, totals or density substitution."""
    if part.ComponentAssembly.RootComponent is not None:
        raise ValueError("assembly not supported")
    bodies = []
    seen = set()
    for body in part.Bodies:
        tag = str(body.Tag)
        if len(bodies) >= 32 or not body.IsSolidBody or tag in seen:
            raise ValueError("expected at most 32 distinct solids")
        bodies.append(body)
        seen.add(tag)
    rows = []
    if bodies:
        kg = part.UnitCollection.FindObject("Kilogram")
        rows = [_one(part, uf, body, kg) for body in bodies]
    return {"count": len(rows), "bodies": rows}
