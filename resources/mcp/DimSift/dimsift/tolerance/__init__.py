"""Local tolerance calculations for review, with no drawing release authority."""

from ._geometry import datum, gdt
from ._measure import capability, measurement
from ._stack import allocate, fit, stack, witness
from ._values import fields, plain, require

__all__ = ["calculate", "descriptions"]

_TOOLS = {
    "fit": fit,
    "stack": stack,
    "allocate": allocate,
    "witness": witness,
    "measurement": measurement,
    "capability": capability,
    "datum": datum,
    "gdt": gdt,
}

_INPUTS = {
    "fit": "hole and shaft [min,max], position_diameter, radial_error, required_radial.",
    "stack": "variables {name:[min,max]}, terms {name:coefficient}, optional limits [min,max] and offset.",
    "allocate": "variables {name:[min,max]}, terms {name:coefficient}, limits [min,max], "
    "weights {name:positive_weight} for adjustable half-widths, optional offset.",
    "witness": "variables {name:[min,max]}, terms {name:coefficient}, limits [min,max], "
    "constraints [{terms,limits,optional offset}], optional offset. Up to 5 variables.",
    "measurement": "limits [min,max], readings [value,...], expanded_uncertainty.",
    "capability": "limits [min,max], samples [value,...]. Optional stable, independent, normal "
    "booleans and positive within_sigma.",
    "datum": "contacts [{id,normal:[x,y,z],points:[[x,y,z],...]}] in locating order.",
    "gdt": "kind, tolerance. position needs diameter boolean and axis_errors [[dx,dy,z],...]. "
    "parallelism needs surfaces [[height,...],...] and common boolean. Both require "
    "datums [name,...] and accept expected_datums. flatness needs points [[x,y,z],...].",
}


def descriptions() -> dict[str, str]:
    """Return the same input hints to the CLI and MCP server."""
    return {name: f"{func.__doc__} Input in mm. {_INPUTS[name]}" for name, func in _TOOLS.items()}


def calculate(request: dict) -> dict:
    """Compute one JSON-compatible request. Raise ValueError for unsupported inputs."""
    fields(request, "tool data")
    tool = request["tool"]
    require(isinstance(tool, str) and tool in _TOOLS, "unknown tool, check --list")
    require(isinstance(request["data"], dict), "data must be a JSON object")
    result = _TOOLS[tool](request["data"])
    return {"tool": tool, "unit": "mm", "release": False, "result": plain(result)}
