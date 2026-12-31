"""Bounded axial extrusions, circular arcs and booleans for reviewed NX plans."""
import math
import solid_ops


def point(axis, level, u, v):
    xyz = [float(u), float(v)]
    xyz.insert("XYZ".index(axis), float(level))
    return xyz


def number(x):
    if type(x) not in (int, float) or not -10000 <= x <= 10000:
        raise ValueError("invalid finite millimetre value")
    return x


def validate(plan):
    if not isinstance(plan, (list, tuple)) or not 1 <= len(plan) <= 200:
        raise ValueError("expected 1..200 features")
    for i, (stage, mode, shape, axis, lo, hi, *args) in enumerate(plan):
        if (not isinstance(stage, str) or not stage.isprintable() or not 1 <= len(stage) <= 64
                or mode not in ("add", "cut") or (not i and mode != "add")
                or axis not in ("X", "Y", "Z") or number(hi)-number(lo) < .001):
            raise ValueError("invalid operation at %d" % (i+1))
        if shape == "cyl":
            u, v, radius = args
            number(u)
            number(v)
            if number(radius) <= .001:
                raise ValueError("invalid radius")
        elif shape == "poly":
            pts, = args
            if not 3 <= len(pts) <= 150 or len(pts[0]) != 2:
                raise ValueError("invalid profile")
            for j, p in enumerate(pts):
                if len(p) not in (2, 4):
                    raise ValueError("expected vertex or arc end and midpoint")
                for x in p:
                    number(x)
                a, b = pts[j-1][:2]
                if math.hypot(p[0]-a, p[1]-b) < .001:
                    raise ValueError("zero edge at step %d" % (i+1))
                if len(p) == 4 and abs((p[2]-a)*(p[1]-b)-(p[3]-b)*(p[0]-a)) < 1e-7:
                    raise ValueError("collinear arc")
        else:
            raise ValueError("unsupported primitive")


def _prism(nx, part, axis, lo, hi, pts, direction):
    def at(p):
        return nx.Point3d(*point(axis, lo, *p[:2]))
    curves = []
    for j, p in enumerate(pts):
        a, b = at(pts[j-1]), at(p)
        if len(p) == 4:
            arc = part.Curves.CreateArc(a, at(p[2:]), b, False)
            curve = arc[0] if isinstance(arc, tuple) else arc
        else:
            curve = part.Curves.CreateLine(a, b)
        curves.append(curve)
    section = part.Sections.CreateSection(.001, .001, .5)
    rule = part.ScRuleFactory.CreateRuleCurveDumb(curves)
    section.AddToSection([rule], curves[0], nx.NXObject.Null, nx.NXObject.Null,
                         at(pts[0]), nx.Section.Mode.Create)
    builder = part.Features.CreateExtrudeBuilder(nx.Features.Extrude.Null)
    try:
        builder.Section = section
        builder.Direction = part.Directions.CreateDirection(
            at(pts[0]), nx.Vector3d(*direction), nx.SmartObject.UpdateOption.WithinModeling)
        builder.Limits.StartExtend.Value.RightHandSide = "0"
        builder.Limits.EndExtend.Value.RightHandSide = solid_ops.length(hi-lo)
        builder.CommitFeature()
    finally:
        builder.Destroy()
    for curve in curves:
        curve.Blank()


def execute(nx, session, plan, progress, runner=None):
    validate(plan)
    part = session.Parts.Work
    if (not part or part.Tag != session.Parts.Display.Tag or list(part.Bodies)
            or part.PartUnits != nx.BasePart.Units.Millimeters or part.ComponentAssembly.RootComponent):
        raise ValueError("empty standalone displayed mm part required")
    uf = nx.UF.UFSession.GetUFSession()
    stages = []
    current = None

    def apply(candidate, current, phase):
        _, mode, shape, axis, lo, hi, *args = candidate
        direction = point(axis, 1, 0, 0)
        if shape == "cyl":
            u, v, r = args
            solid_ops.create(nx, part, "cylinder", dict(origin=point(axis, lo, u, v),
                             dir=direction, d=2*r, h=hi-lo))
        else:
            _prism(nx, part, axis, lo, hi, args[0], direction)
        if current is not None:
            phase("boolean")
            operand, = [b for b in part.Bodies if b.Tag != current.Tag]
            solid_ops.combine(nx, part, current, operand, "unite" if mode == "add" else "subtract")

    for i, step in enumerate(plan):
        stage = step[0]
        try:
            if part.Tag != session.Parts.Work.Tag or part.Tag != session.Parts.Display.Tag:
                raise RuntimeError("part changed")
            if runner is None:
                apply(step, current, lambda phase: None)
                current, = list(part.Bodies)
                if not current.IsSolidBody:
                    raise ValueError("expected a single solid")
            else:
                current = runner(part, uf, i+1, apply)
            if i+1 == len(plan) or plan[i+1][0] != stage:
                stages.append(stage)
                progress(stage)
        except Exception as exc:
            raise RuntimeError("step %d (%s): %s" % (i+1, stage, exc)) from exc
    data = solid_ops.measure(uf, current)
    data.pop("id")
    return dict(data, operations=len(plan), stages=stages)
