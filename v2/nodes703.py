"""NX feature-tree mirror of the middle seed and linear arrays of the side seeds."""

import importlib.util
import math
from pathlib import Path


def _plate():
    source = Path(__file__).resolve().with_name("pattern703.py")
    spec = importlib.util.spec_from_file_location("nxak2_plate703", str(source))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def compile_plan(p):
    job, cuts, expected = _plate().compile_plan(p)
    return dict(job, op="native_nodes"), cuts, expected


def checked_expressions(kind, dimensions, rows):
    if kind != "native_nodes" or type(rows) is not dict:
        raise ValueError("wrong node plate type")
    values = dict(rows)
    row = values.pop("nxak_ycenter", None)
    _plate().checked_expressions("native_pattern", dimensions, values)
    if (type(row) is not dict or set(row) != {"mm", "formula"}
            or type(row["mm"]) not in (int, float)
            or not math.isclose(row["mm"], dimensions["width"] / 2, abs_tol=1e-6)
            or type(row["formula"]) is not str or row["formula"].replace(" ", "") != "nxak_width/2"):
        raise ValueError("mirror plane must bisect the width")
    return rows


def _check_holes(nx, uf, body, p):
    _plate()._check_holes(nx, uf, body, p)


def _mirror(nx, part, seed, width, update):
    mirror = part.Features.CreateMirrorFeatureBuilder(nx.Features.Feature.Null)
    try:
        mirror.FeatureSet.Add(seed)
        mirror.PlaneOption = nx.Features.MirrorFeatureBuilder.PlaneOptions.New
        normal = nx.Vector3d(0., 1., 0.)
        plane = part.Planes.CreatePlane(nx.Point3d(0., width / 2, 0.), normal, update)
        plane.SetMethod(nx.PlaneTypes.MethodType.PointDir)
        expr = part.Expressions.CreateWithUnits("nxak_ycenter=nxak_width/2",
                                               part.UnitCollection.GetBase("Length"))
        unit = nx.Scalar.DimensionalityType.Length
        y = part.Scalars.CreateScalarExpression(expr, unit, update)
        zero = part.Scalars.CreateScalar(0., unit, update)
        point = part.Points.CreatePoint(zero, y, zero, update)
        direction = part.Directions.CreateDirection(nx.Point3d(0., 0., 0.), normal, update)
        plane.SetGeometry([point, direction])
        plane.Evaluate()
        mirror.PlaneConstructor = plane
        if not mirror.Validate():
            raise RuntimeError("mirror validation failed")
        return mirror.CommitFeature()
    finally:
        mirror.Destroy()


def _array(nx, gu, part, seeds, update):
    pattern = part.Features.CreatePatternFeatureBuilder(nx.Features.Feature.Null)
    try:
        pattern.FeatureList.Add(seeds)
        pattern.PatternMethod = nx.Features.PatternFeatureBuilder.PatternMethodOptions.Simple
        pattern.PatternService.PatternType = gu.PatternDefinition.PatternEnum.Linear
        layout = pattern.PatternService.RectangularDefinition
        layout.XDirection = part.Directions.CreateDirection(
            nx.Point3d(0., 0., 0.), nx.Vector3d(1., 0., 0.), update)
        layout.XSpacing.NCopies.SetFormula("2")
        layout.XSpacing.PitchDistance.SetFormula("2*nxak_pitch")
        if not pattern.Validate():
            raise RuntimeError("linear pattern validation failed")
        return pattern.CommitFeature()
    finally:
        pattern.Destroy()


def execute(nx, session, job, expected):
    p = job["params"]
    plan, _, volume = compile_plan(p)
    if job != plan or expected != volume:
        raise ValueError("inconsistent node plate plan")
    import NXOpen.GeometricUtilities as gu

    plate = _plate()
    helper = plate._native()
    ops = helper._operations()
    part = session.Parts.Work
    helper._active(nx, session, part, 0)
    values = plate._derived(p)
    helper._expressions(part, ops, p, plate.NAMES,
                        [(n, formula, values[n]) for n, formula in plate.FORMULAS.items()])
    origin = nx.Point3d(0., 0., 0.)
    with ops.builder(part, nx, "BlockFeature") as block:
        block.SetOriginAndLengths(origin, "nxak_length", "nxak_width", "nxak_height")
        block.CommitFeature()
    target, = helper._active(nx, session, part, 1)
    update = nx.SmartObject.UpdateOption.WithinModeling
    unit = nx.Scalar.DimensionalityType.Length
    expressions = {expr.Name: expr for expr in part.Expressions}

    def seed(x, y):
        # Create a subtractive feature, not a separate cylinder and boolean.
        sx, sy = [part.Scalars.CreateScalarExpression(expressions["nxak_" + n], unit, update)
                  for n in (x, y)]
        sz = part.Scalars.CreateScalar(0., unit, update)
        point = part.Points.CreatePoint(sx, sy, sz, update)
        direction = part.Directions.CreateDirection(origin, nx.Vector3d(0., 0., 1.), update)
        with ops.builder(part, nx, "Cylinder") as cutter:
            cutter.Axis = part.Axes.CreateAxis(point, direction, update)
            cutter.ParentAssociativity = True
            cutter.Diameter.RightHandSide = "nxak_d"
            cutter.Height.RightHandSide = "nxak_height"
            cutter.BooleanOption.Type = gu.BooleanOperation.BooleanType.Subtract
            cutter.BooleanOption.SetTargetBodies([target])
            return cutter.CommitFeature()

    # Mirroring a whole array can omit its instances. Keep these parents independent.
    _mirror(nx, part, seed("mid", "margin"), p["width"], update)
    _array(nx, gu, part, [seed("left", "margin"), seed("left", "back")], update)
    body, = helper._active(nx, session, part, 1)
    uf = nx.UF.UFSession.GetUFSession()
    plate._check_holes(nx, uf, body, p)
    actual = ops.measure(uf, body)["volume_mm3"]
    if not math.isclose(actual, expected, rel_tol=1e-6, abs_tol=min(.001, expected*1e-4)):
        raise RuntimeError("plate volume mismatch")
    return actual
