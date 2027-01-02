# SPDX-License-Identifier: LicenseRef-NXAK-Personal-1.1
"""Offline V2 guide tools. Never create a session, run a Journal or stage a job."""
import math

import continuity776
import surface776


def _bounded(params):
    """Check size and depth without serializing an untrusted object."""
    if type(params) is not dict:
        raise ValueError("expected surface parameters")
    sew = set(params) == {"sew"}
    max_depth = 7 if sew else (6 if {"ruled", "bridge"} & params.keys() else 5)
    max_nodes = 12000 if sew else 1800
    count = 0
    stack = [(params, 0)]
    while stack:
        value, depth = stack.pop()
        count += 1
        if count > max_nodes or depth > max_depth:
            raise ValueError("surface request too large")
        if type(value) is list:
            if len(value) > (32 if sew and depth == 2 else 18):
                raise ValueError("oversized surface array")
            stack.extend((v, depth+1) for v in value)
        elif type(value) is dict:
            if len(value) > 10 or any(type(k) is not str or len(k) > 24 for k in value):
                raise ValueError("invalid surface fields")
            stack.extend((v, depth+1) for v in value.values())
        elif type(value) is str and value in ("u0", "u1", "v0", "v1", "g1", "g2"):
            continue
        elif type(value) is bool:
            continue
        elif type(value) not in (int, float) or not -10000 <= value <= 10000:
            raise ValueError("invalid surface input value")


def _single(params):
    if set(params)-{"a", "uv"}:
        raise ValueError("one surface accepts a and optional uv only")
    p = surface776.validate(params["a"])
    uv = params.get("uv", [[.5, .5]])
    if type(uv) is not list or not 1 <= len(uv) <= 16:
        raise ValueError("expected 1..16 UV pairs")
    points = []
    for pair in uv:
        if type(pair) is not list or len(pair) != 2:
            raise ValueError("expected [u,v]")
        points.append(dict(uv=list(pair), point_mm=surface776.point(p, *pair)))

    def stations(knots):
        out = set(knots)
        out.update((a+b)/2 for a, b in zip(knots, knots[1:]) if a < b)
        return sorted(out)

    us, vs = stations(p["knots_u"]), stations(p["knots_v"])
    singular = []
    for u in us:
        for v in vs:
            j = continuity776._jet(p, u, v, False, False)
            x, y = j["du"], j["dv"]
            lx, ly = math.hypot(*x), math.hypot(*y)
            area = math.hypot(*continuity776._cross(x, y))
            if min(lx, ly) < 1.e-9 or area <= lx*ly*1.e-7:
                singular.append([u, v])
    nu, nv = len(p["poles"][0]), len(p["poles"])
    bezier = (p["degree_u"]+1, p["degree_v"]+1) == (nu, nv)
    return dict(mode="surface", scope="control_net", form="bezier" if bezier else "nurbs",
                rational=len({w for row in p["weights"] for w in row}) > 1,
                poles_u=nu, poles_v=nv, degree_u=p["degree_u"], degree_v=p["degree_v"],
                points=points, samples=len(us)*len(vs), regular_at_samples=not singular,
                singular_count=len(singular), singular_uv=singular[:8],
                limitations=["knots_and_midpoints_only", "no_self_intersection_check",
                             "not_an_NX_body_check"])


def _seam(params):
    required = {"a", "edge_a", "b", "edge_b"}
    optional = {"reverse", "samples_per_span", "gap_mm", "angle_deg", "curvature_per_mm"}
    if not required <= params.keys() or params.keys()-required-optional:
        raise ValueError("expected two control nets and two boundary names")
    n = params.get("samples_per_span", 8)
    if type(n) is not int or not 2 <= n <= 16:
        raise ValueError("use 2..16 subdivisions per merged span")
    result = continuity776.check(**params)
    result["singular_count"] = len(result["singular_samples"])
    result["singular_samples"] = result["singular_samples"][:8]
    result["mode"] = "seam"
    return result


def _bezier_cells(sheets):
    """Insert every internal knot to full span multiplicity in homogeneous space."""
    import trim776
    from sew_plan776 import _spans

    cells = []
    for sheet in sheets:
        p = surface776.validate(sheet)
        us, vs = _spans(p["knots_u"]), _spans(p["knots_v"])
        if len(cells)+len(us)*len(vs) > 32:
            raise ValueError("Bezier split exceeds 32 sheets")
        for v in vs:
            for u in us:
                cell = trim776._net(dict(surface=p, u=u, v=v))
                if (len(cell["poles"]) != p["degree_v"]+1
                        or len(cell["poles"][0]) != p["degree_u"]+1):
                    raise ValueError("incomplete Bezier extraction")
                # Defaults recreate exactly these clamped degrees and knots.
                compact = dict(poles=cell["poles"])
                if any(w != 1. for row in cell["weights"] for w in row):
                    compact["weights"] = cell["weights"]
                if surface776.validate(compact) != cell:
                    raise ValueError("Bezier knot or weight mismatch")
                # Independent UV remap sanity check, not a proof of regularity.
                for a, b in ((0.,0.), (1.,0.), (1.,1.), (0.,1.), (.25,.75), (.5,.5), (.75,.25)):
                    source = surface776._evaluate(p, u[0]+a*(u[1]-u[0]), v[0]+b*(v[1]-v[0]))
                    if surface776._distance(source, surface776._evaluate(cell, a, b)) > 1.e-8:
                        raise ValueError("Bezier extraction changed surface geometry")
                cells.append(compact)
    return cells


def _sew(spec):
    from copy import deepcopy
    import background_shapes
    import sew_plan776

    if type(spec) is not dict or set(spec)-{"split_spans"} != {"sheets", "tolerance_mm"}:
        raise ValueError("sew expects sheets, tolerance_mm and optional split_spans")
    split = spec.get("split_spans", False)
    if type(split) is not bool:
        raise ValueError("split_spans must be boolean")
    tol = spec["tolerance_mm"]
    original = spec["sheets"]
    source_volume = volume = sew_plan776.estimate_volume(original, tol)
    if split:
        sheets = _bezier_cells(original)
        # Repeat the full-edge proof and integration on the actual output.
        # An unsplit neighboring edge (a T-junction) fails closed here.
        volume = sew_plan776.estimate_volume(sheets, tol)
        if not math.isclose(volume, source_volume, rel_tol=1.e-8, abs_tol=0.):
            raise ValueError("Bezier split volume mismatch")
    else:
        sheets = deepcopy(original)
    args = dict(shape="surface_sew", params=dict(sheets=sheets, tolerance_mm=tol, expected_mm3=volume))
    background_shapes.recipe(args)
    return dict(mode="sew", scope="plan_volume_estimate", estimated_mm3=volume,
                split_spans=split, source_estimated_mm3=source_volume, source_sheet_count=len(original),
                sheet_count=len(sheets), submit_arguments=args,
                seam_report=sew_plan776.seam_report(sheets, tol),
                sampled_only=True, model_modified=False, submitted=False, execution_verified=False,
                limitations=["design_estimate_only", "no_self_intersection_check",
                             "no_NX_sewing_or_measurement", "not_whole_part_verification"])


def nxak_check_surface(params: dict[str, object]) -> dict[str, object]:
    """Preflight a Bezier/NURBS sheet or its G0/G1/G2 seam offline. No NX or writes.

    For a closed shell use {"sew":{"sheets":[patch1,patch2,...],"tolerance_mm":0.001}}.
    Supply 4..32 patches (<=1728 poles total) and 0.0001..0.01 mm sewing tolerance.
    Optional sew.split_spans=true extracts exact rational Bezier spans.
    Rejects T-junctions, over 32 output sheets, volume drift and oversized jobs.
    Returns surface_sew arguments with a quadrature estimate for expected_mm3.
    Inspect seam_report for gaps and normal angles. Complete sampling does not
    certify G1 or determine which edges should be sharp.
    No self-intersection, measured volume or whole-part verification.
    For an open revolved sheet, use {"revolve":{"origin":[0,0,0],"axis":[0,0,1],
    "radial":[1,0,0],"angle_deg":120,"poles":[[10,0],[12,5],[8,10]]}}.
    Poles are [radius,height] in mm. Optional degree, weights and clamped knots.
    For a ruled sheet use {"ruled":{"curves":[curve1,curve2],"reverse_second":false}}.
    Each curve uses degree, XYZ poles and optional weights and knots. Equal degrees.
    For a Coons patch use {"coons":{"u0":points,"u1":points,"v0":points,"v1":points}}.
    Each boundary takes 2..6 Bezier control points in increasing parameter order.
    Use bridge={a,edge_a,b,edge_b,continuity} for complete Bezier edges; continuity
    is g1 or g2. Optional reverse, scale_a, scale_b. Sampled joins only, not sewn.
    Only regular sampled plans return submit_arguments for separate background use.
    Example params for a single sheet and UV point in mm:
    {"a":{"poles":[[[0,0,0],[1,0,0]],[[0,1,0],[1,1,1]]]},"uv":[[0.5,0.5]]}
    Example params for two matching edges:
    {"a":{"poles":[[[0,0,0],[1,0,0]],[[0,1,0],[1,1,0]]]},"edge_a":"u1",
     "b":{"poles":[[[1,0,0],[2,0,0]],[[1,1,0],[2,1,0]]]},"edge_b":"u0"}

    Use 2..12 rows (V) and columns (U) of XYZ poles. Optional weights, degree_u,
    degree_v (1..5), knots_u, knots_v (clamped 0..1). Single: up to 16 UV pairs.
    Seam: edges u0/u1/v0/v1, reverse for opposite parameter direction, optional
    samples_per_span (2..16), gap_mm, angle_deg, curvature_per_mm. Samples need
    matching normalized parameters. Null grades mean indeterminate. Reports at
    most 8 singular locations. No between-sample, solid, or execution guarantee.
    """
    _bounded(params)
    if "sew" in params:
        if set(params) != {"sew"}:
            raise ValueError("sew must be supplied alone")
        return _sew(params["sew"])
    generators = {"revolve", "ruled", "coons", "bridge"} & params.keys()
    if generators:
        kind = next(iter(generators))
        if set(params) - {kind, "uv"}:
            raise ValueError("supply a single sheet generator and optional uv")
        if kind == "ruled":
            import ruled_sheet776
            args = dict(shape="surface_patch", params=ruled_sheet776.patch(params[kind]))
            conversion = dict(scope="common_knot_refinement", execution_verified=False)
        else:
            if kind == "revolve":
                import revolve_sheet776 as generator
            elif kind == "bridge":
                import bridge_sheet776 as generator
            else:
                import coons_sheet776 as generator
            conversion = generator.plan(params[kind])
            args = conversion.pop("submit_arguments")
        report = _single(dict(a=args["params"], uv=params.get("uv", [[.5,.5]])))
        report.update(construction=kind, conversion=conversion,
                      sampled_only=True, model_modified=False, submitted=False, execution_verified=False)
        if report["regular_at_samples"]:
            report["submit_arguments"] = args
        return report
    if "a" not in params:
        raise ValueError("missing first control net a")
    report = _seam(params) if "b" in params else _single(params)
    report.update(sampled_only=True, model_modified=False, submitted=False,
                  execution_verified=False)
    return report


def register(server):
    server.add_tool(nxak_check_surface)
