"""Native XY sketch with driving dimensions and associated Z extrusion (NX Python 3.7+)."""
import importlib.util
import math
from pathlib import Path


def compile_plan(p):
    if type(p) is not dict or set(p) != {"length", "width", "height"}:
        raise ValueError("native_sketch requires length, width, height")
    if any(type(v) not in (int, float) or not 0.1 <= v <= 100000 for v in p.values()):
        raise ValueError("invalid native sketch dimensions")
    volume = p["length"] * p["width"] * p["height"]
    return {"op": "native_sketch", "params": dict(p)}, [], volume


def _operations():
    path = Path(__file__).resolve().with_name("solid_ops.py")
    spec = importlib.util.spec_from_file_location("nxak2_sketch_solid_ops", str(path))
    ops = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(ops)
    return ops


def _rectangle(nx, part, length, width, inputs):
    S = nx.Sketch
    builder = part.Sketches.CreateNewSketchInPlaceBuilder(S.Null)
    try:
        sketch = builder.Commit()
    finally:
        builder.Destroy()
    pts = [nx.Point3d(x, y, 0.0) for x, y in
           ((0.0, 0.0), (length, 0.0), (length, width), (0.0, width))]
    lines = [part.Curves.CreateLine(p, pts[(i + 1) % 4]) for i, p in enumerate(pts)]

    def geom(i, pt=S.ConstraintPointType.NotSet):
        g = S.ConstraintGeometry()
        g.Geometry = lines[i]
        g.PointType = pt
        g.SplineDefiningPointIndex = 0
        return g

    def vertex(i, assoc):
        d = S.DimensionGeometry()
        d.Geometry = lines[i]
        d.AssocType = assoc
        d.AssocValue = 0
        d.HelpPoint = nx.Point3d(0.0, 0.0, 0.0)
        d.View = nx.NXObject.Null
        return d

    sketch.Activate(S.ViewReorient.FalseValue)
    try:
        for line in lines:
            sketch.AddGeometry(line, S.InferConstraintsOption.InferNoConstraints)
        # One fixed vertex anchors the profile. Do not fix either driving edge.
        for i in range(4):
            sketch.CreateCoincidentConstraint(geom(i, S.ConstraintPointType.EndVertex),
                                              geom((i + 1) % 4, S.ConstraintPointType.StartVertex))
            if i % 2:
                sketch.CreateVerticalConstraint(geom(i))
            else:
                sketch.CreateHorizontalConstraint(geom(i))
        sketch.CreateFixedConstraint(geom(0, S.ConstraintPointType.StartVertex))
        dims = [(S.ConstraintType.HorizontalDim, nx.Point3d(length/2, -width*.2, 0.), inputs["length"]),
                (S.ConstraintType.VerticalDim, nx.Point3d(length*1.2, width/2, 0.), inputs["width"])]
        for i, (kind, pos, expr) in enumerate(dims):
            sketch.CreateDimension(kind, vertex(i, S.AssocType.StartPoint),
                                   vertex(i, S.AssocType.EndPoint), pos, expr,
                                   S.DimensionOption.CreateAsDriving)
        sketch.Update()
        status, free = sketch.GetStatus()
        # NX 1980+ may postpone constraint-status evaluation even after Update.
        # Calculate while the sketch is still active; never infer success from DOF alone.
        if status == S.Status.NotEvaluated and hasattr(sketch, "CalculateStatus"):
            sketch.CalculateStatus()
            status, free = sketch.GetStatus()
        if status != S.Status.WellConstrained or free != 0:
            raise RuntimeError("rectangle did not solve to zero degrees of freedom")
    finally:
        sketch.Deactivate(S.ViewReorient.FalseValue, S.UpdateLevel.Model)
    return lines


def _extrude(nx, part, lines):
    origin = nx.Point3d(0.0, 0.0, 0.0)
    section = part.Sections.CreateSection(0.001, 0.001, 0.5)
    rule = part.ScRuleFactory.CreateRuleCurveDumb(lines)
    section.AddToSection([rule], lines[0], nx.NXObject.Null, nx.NXObject.Null,
                         origin, nx.Section.Mode.Create)
    builder = part.Features.CreateExtrudeBuilder(nx.Features.Extrude.Null)
    try:
        builder.Section = section
        builder.Direction = part.Directions.CreateDirection(
            origin, nx.Vector3d(0.0, 0.0, 1.0), nx.SmartObject.UpdateOption.WithinModeling
        )
        builder.Limits.StartExtend.Value.RightHandSide = "0"
        builder.Limits.EndExtend.Value.RightHandSide = "nxak_height"
        builder.CommitFeature()
    finally:
        builder.Destroy()


def execute(nx, session, job, expected):
    plan, _, volume = compile_plan(job["params"])
    if plan != job or volume != expected:
        raise ValueError("inconsistent native sketch plan")
    part = session.Parts.Work
    if (part.Tag != session.Parts.Display.Tag or part.PartUnits != nx.BasePart.Units.Millimeters
            or list(part.Bodies) or list(part.Sketches)):
        raise RuntimeError("expected an empty displayed metric part")
    ops = _operations()
    p = plan["params"]
    mm = part.UnitCollection.GetBase("Length")
    inputs = {}
    for name in ("length", "width", "height"):
        expr = part.Expressions.CreateWithUnits("nxak_" + name + "=" + ops.length(p[name]), mm)
        if expr.Name != "nxak_" + name or not math.isclose(expr.Value, p[name], abs_tol=1e-8):
            raise RuntimeError("unexpected NX sketch expression")
        inputs[name] = expr
    dims = [float(p[k]) for k in ("length", "width", "height")]
    lines = _rectangle(nx, part, dims[0], dims[1], inputs)
    _extrude(nx, part, lines)
    if session.Parts.Work.Tag != part.Tag or session.Parts.Display.Tag != part.Tag:
        raise RuntimeError("native sketch work part changed")
    body, = list(part.Bodies)
    if not body.IsSolidBody:
        raise RuntimeError("expected a single solid")
    reading = ops.measure(nx.UF.UFSession.GetUFSession(), body)
    if (not math.isclose(reading["volume_mm3"], expected, rel_tol=1e-6, abs_tol=min(.001, expected*1e-4))
            or not all(abs(x-y) <= .002 for x, y in zip(reading["bounds_mm"], [0., 0., 0.] + dims))):
        raise RuntimeError("native sketch extrusion mismatch")
    return reading["volume_mm3"]
