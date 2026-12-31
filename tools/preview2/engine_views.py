"""Offline flange projections. This module does not open NX or issue requests."""
if __package__:
    from . import flange_spec
else:
    import flange_spec


def payload(engine, params_mm):
    """Project validated metric geometry, never infer or change the chosen engine.

    The foreground step describes the fixed P9 flange, not a wire request.
    Absolute plan bounds require it as the first and only step on the approved
    empty millimetre test part (work and display). P9 otherwise shifts the
    centre to the previous maximum X plus 20 mm clearance plus 40 mm radius.
    The execution adapter must verify these live conditions separately.
    """
    if type(engine) is not str or engine not in ("background", "foreground"):
        raise ValueError("unsupported_engine")
    try:
        params = flange_spec.normalize(params_mm, "mm")
    except ValueError:
        raise ValueError("unsupported_geometry") from None
    if engine == "background":
        return {"shape": "flange", "params": params}
    if params != {"od": 80, "id": 30, "h": 10, "pcd": 60, "hole_d": 8, "count": 4}:
        raise ValueError("unsupported_geometry")
    return {"step": "flange"}
