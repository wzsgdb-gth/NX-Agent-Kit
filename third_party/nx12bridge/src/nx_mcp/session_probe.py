"""Read-only feature checks for the NX main thread. Python 3.7 compatible."""
import importlib
import sys

BUILDERS = {
    "nx_extrude": ("Features.CreateExtrudeBuilder",),
    "nx_edge_blend": ("Features.CreateEdgeBlendBuilder",),
    "nx_chamfer": ("Features.CreateChamferBuilder",),
    "nx_create_sketch": ("Sketches.CreateSketchInPlaceBuilder2",),
    "nx_hole": ("Sketches.CreateSketchInPlaceBuilder2", "Features.CreateExtrudeBuilder"),
}
MODULES = {
    "NXOpen.Motion": ("nx_motion_setup", "nx_motion_link", "nx_motion_joint",
                      "nx_motion_driver", "nx_motion_solve"),
    "NXOpen.Drawings": ("nx_create_drawing_sheet",),
}


def available(obj, dotted):
    try:
        for key in dotted.split("."):
            obj = getattr(obj, key)
        return callable(obj)
    except Exception:
        return False


def inspect_session(executor, load=importlib.import_module):
    names = set(executor._handlers)
    blocked = {}
    checked = set()
    def require(name, ok, reason):
        if name in names:
            checked.add(name)
            if not ok:
                blocked[name] = reason

    for module, tools in MODULES.items():
        if names.intersection(tools):
            try:
                load(module)
                ok = True
            except Exception:
                ok = False
            for name in tools:
                require(name, ok, "missing module: " + module)
    try:
        part = executor.session.Parts.Work
    except Exception:
        part = None
    for name, paths in BUILDERS.items():
        for path in paths:
            require(name, part is not None and available(part, path),
                    "open a work part" if part is None else "missing API: " + path)
    require("nx_export_step", available(executor.session, "DexManager.CreateStepCreator"),
            "missing API: DexManager.CreateStepCreator")
    require("nx_shell", False, "opening shell unavailable in this backend")
    return dict(schema=1, nx_version=str(executor.nx_version),
                python=sys.version.split()[0], work_part=part is not None,
                handlers=sorted(names), checked=sorted(checked), blocked=blocked)
