# SPDX-License-Identifier: LicenseRef-NXAK-Personal-1.1
"""Read-only reference for the local compound compiler, independent of NX docs.

Each example is a synthetic single operation. Its fields are compiled in an
offline contract test. Examples are not executable jobs, volume estimates,
geometry guarantees, or observations of any user's part or installation.
"""
from copy import deepcopy

import compound69
import runtime774
import solid_ops


_ORIGIN = [0, 0, 0]
_Z = [0, 0, 1]
_RECT = [[0, 0], [40, 0], [40, 30], [0, 30]]
_HOLE = dict(x=8, y=8, d=4, top=10, depth=10, through=True)
_EDGE = dict(size=1, edges=[[0, 0, 10, 40, 0, 10]])
_THREAD = dict(origin=_ORIGIN, axis=_Z, internal=False, major=10, minor=9, pitch=1)

# Required keys and types are illustrated by concrete values. Optional
# fields are intentionally omitted from these minimal examples.
_STEPS = {
    "box": (dict(l=40, w=30, h=10), "origin", "origin is the lower XYZ corner. Use l, w, h."),
    "sphere": (dict(d=8), "center", "Use center XYZ, not origin. d is diameter."),
    "cylinder": (dict(d=10, h=12), "origin dir", "dir is the extrusion vector direction, default +Z."),
    "cone": (dict(d1=10, d2=6, h=12), "origin dir", "End diameters d1 and d2 differ. dir defaults to +Z."),
    "extrude": (dict(vertices=_RECT, distance=10), "holes offset reverse",
                "XY polygon, holes [x,y,d]. Omit holes or pass holes=[] for none. offset=0, reverse=False."),
    "revolve": (dict(vertices=[[0, 2], [10, 2], [10, 5], [0, 5]],
                     axis_start=[0, 0], axis_end=[1, 0], angle=360), "reverse",
                "One convex XY polygon on one side of the XY axis line. angle in degrees, reverse=False."),
    "prism": (dict(origin=_ORIGIN, u=[1, 0, 0], normal=_Z, vertices=_RECT, distance=10), "",
              "Local XY polygon in the orthogonal u, normal cross u basis."),
    "arc_extrude": (dict(center=[0, 0], radius=10, start_deg=0, end_deg=90,
                         closure="sector", distance=10), "offset reverse",
                    "XY arc. Positive sweep below 360 degrees. closure is chord or sector."),
    "freeform": (dict(length=40, width=30, heights=[[5, 5, 5, 5], [5, 6, 6, 5],
                                                   [5, 6, 6, 5], [5, 5, 5, 5]]), "",
                 "4 by 4 positive nonplanar roof control heights, rows along Y. Solid starts at Z=0."),
    "hole": (_HOLE, "", "Vertical -Z from top. depth must match actual cut. through is boolean."),
    "grid": (dict(_HOLE, rows=2, cols=3, pitch_x=10, pitch_y=10), "",
             "x,y mark first hole. Use zero pitch exactly on singleton axes. 2..32 holes."),
    "circle": (dict(_HOLE, x=20, y=15, count=4, radius=8), "start_deg",
               "x,y are pattern center. radius locates hole centers. 2..32 holes, start_deg defaults to 0."),
    "chamfer": (_EDGE, "", "size and 1..32 straight-edge bounds [xmin,ymin,zmin,xmax,ymax,zmax]."),
    "fillet": (_EDGE, "", "size is radius. Use straight-edge bounding boxes, not edge indices."),
    "section_prism": (dict(axis="Z", lo=0, hi=10, vertices=_RECT), "",
                      "X/Y/Z uses YZ/XZ/XY. After first XY pair, [u,v,arc_u,arc_v] ends an arc."),
    "constrained_profile": (dict(points=_RECT, height=10), "regenerate",
                            "3..64 ordered XY vertices, one simple straight-sided loop. Slopes allowed. Do not repeat start."
                            " Optional regenerate={points,height} must keep the anchor, each XY component sign and turn orientation."),
    "section_loft": (dict(axis="Z", sections=[dict(at=0, center=[0, 0], radius=3),
                                              dict(at=6, center=[0, 1], radius=2)]), "",
                     "X/Y/Z. 2..16 increasing stations, all {at,center,radius} or all {at,vertices}."),
    "path_sweep": (dict(points=[[0, 0, 0], [60, 0, 0], [60, 50, 0]],
                        bend_radii=[10], od=8, id=4), "",
                   "One bend radius per interior XYZ point. id=0 for solid."
                   " For a straight, two-point path pass bend_radii=[]."),
    "spring": (dict(origin=_ORIGIN, axis=_Z, radial=[1, 0, 0], mean_diameter=30,
                    wire_diameter=3, pitch=6, turns=3, hand="right"), "",
               "radial perpendicular to axis. hand left/right, turns 0.25..32."),
    "native_shell": (dict(thickness=1, openings=[], walls=[dict(origin=[0, 5, 5], axis=[1, 0, 0])]), "",
                     "Once per part. openings are face interior XYZ points, [] for closed shell."
                     " walls contain retained outer points and inward axes."),
    "face_draft": (dict(origin=_ORIGIN, axis=_Z, angle=2, faces=[dict(point=[40, 15, 5], normal=[1, 0, 0])]), "",
                   "Neutral plane origin and axis. Signed angle in degrees. Planar face point and outward normal."),
    "profile_hole": (dict(origin=[8, 8, 10], axis=[0, 0, -1], diameter=4, depth=10, through=True), "form",
                     "Inward normal axis. form defaults to simple. Through depth equals stock thickness."
                     " Blind depth excludes the tip, tip_angle defaults to 180. Include angles in degrees."),
    "symbolic_thread": (_THREAD, "length hand",
                        "Full cylinder. internal is boolean, hand left/right defaults to right. No tooth cut."),
    "detailed_thread": (dict(_THREAD, length=10), "hand",
                        "Explicit length, 4..40 turns. internal is boolean. hand left/right defaults to right."),
    "native_variable_blend": (dict(start=[0, 0, 10], end=[40, 0, 10], start_radius=1, end_radius=2), "",
                              "XYZ endpoints of one straight edge. Radius follows endpoint order."),
    "native_face_blend": (dict(first=[20, 15, 10], second=[20, 0, 5], side="convex", radius=1), "",
                          "Interior XYZ points of adjacent planar supports. side convex or concave."),
}

_TOOL = solid_ops.SHAPES + ("section_prism", "prism", "arc_extrude")
_FIRST = compound69.BASE_OPS + ("extrude", "revolve", "freeform")
_SINGLE = compound69.BASE_OPS + ("freeform", "section_prism")


def lookup(operation=""):
    """List or describe compound operations. Accept only exact operation names."""
    if type(operation) is not str or operation and operation not in _STEPS:
        raise ValueError("unknown compound operation; omit operation to list exact names")
    result = dict(scope="compound_fields", units="mm", execution_verified=False,
                  submitted=False, model_modified=False, synthetic_example=True,
                  rules=["Use emit('name', field=value, ...), then one final expect(design_volume_mm3).",
                         "Examples are individual synthetic steps. No file paths or arbitrary calls.",
                         "Use literal True/False. Literal [] only for native_shell openings, path_sweep bend_radii or extrude holes.",
                         "Never mix Python-only and C#-only steps. Use compound preflight before submission."])
    if not operation:
        return dict(result, operations=sorted(_STEPS))
    fields, optional, hint = _STEPS[operation]
    position = ("first_or_later" if operation in _TOOL else "first" if operation in _FIRST else
                "last_after_base" if operation in compound69.FINAL_OPS else "after_base")
    engine = ("python" if operation in compound69.PYTHON_OPS else
              "csharp" if operation in runtime774.CSHARP_ONLY_STEPS else "auto")
    conditions = {}
    if operation in _TOOL:
        conditions["later_step_only"] = dict(required=["mode"], choices=list(solid_ops.MODES))
    if operation == "profile_hole":
        conditions = {"through=False": dict(optional=["tip_angle"]),
                      "form=counterbore": dict(required=["head_diameter", "head_depth"]),
                      "form=countersink": dict(required=["head_diameter", "head_angle"])}
    args = ", ".join(k+"="+repr(v) for k, v in fields.items())
    return dict(result, operation=operation, position=position, allowed_alone=operation in _SINGLE,
                engine=engine, required=list(fields), optional=optional.split(), conditions=conditions,
                notes=hint, example_step=dict(op=operation, **deepcopy(fields)),
                emit_example="emit("+repr(operation)+", "+args+")")


def nxak_operation_info(operation: str = "") -> dict[str, object]:
    """List compound emit names or inspect one exact name, e.g. profile_hole.

    Returns field names, placement, engine routing and a synthetic step example.
    No NX calls or execution. Examples do not include the required final expect().
    """
    return lookup(operation)


def register(server):
    server.add_tool(nxak_operation_info)
