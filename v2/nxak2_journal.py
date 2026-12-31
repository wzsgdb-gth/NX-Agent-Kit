"""Play manually in an idle NX test session. Bounded, foreground, read only."""

import os
from pathlib import Path

LISTS = {
    "nx_list_bodies": ("Bodies", "body"),
    "nx_list_sketches": ("Sketches", "sketch"),
    "nx_list_features": ("Features", "feature"),
    "nx_list_drawing_sheets": ("DrawingSheets", "sheet"),
}
INSPECT = (*LISTS, "nx_feature_health", "nx_toolbox", "nx_capabilities")


def inspect_session(session, method):
    if method == "nx_release":
        return {"release_requested": True, "model_modified": False}
    if method not in ("nx_status", "nx_part_info", *INSPECT):
        raise ValueError("unknown read operation")
    part = session.Parts.Work
    if method in ("nx_toolbox", "nx_capabilities"):
        checks = {
            tool: part is not None and hasattr(part, attr)
            for tool, (attr, _) in LISTS.items()
        }
        checks["nx_feature_health"] = checks["nx_list_features"]
        return {
            "work_part": part is not None,
            "collections_present": checks,
            "execution_verified": False,
        }
    if method in LISTS or method == "nx_feature_health":
        if part is None:
            raise RuntimeError("no work part")
        attr, kind = LISTS.get(method, ("Features", "feature"))
        rows = []
        for index, obj in enumerate(getattr(part, attr)):
            if index >= 50:
                break
            row = {
                "id": str(obj.Tag),
                "kind": kind,
                "part_id": str(part.Tag),
                "name": "".join(
                    c for c in str(getattr(obj, "Name", "") or "") if c.isprintable()
                )[:80 if kind == "sheet" else 32],
            }
            if method == "nx_list_features":
                value = str(getattr(obj, "FeatureType", "") or "")
                row["feature_type"] = "".join(c for c in value if c.isprintable())[:48]
            if method == "nx_feature_health":
                for field, member in (
                    ("errors", "GetFeatureErrorMessages"),
                    ("warnings", "GetFeatureWarningMessages"),
                ):
                    fn = getattr(obj, member, None)
                    row[field] = len(fn()) if callable(fn) else None
                row["suppressed"] = getattr(obj, "Suppressed", None)
            rows.append(row)
        else:
            return {"status": "success", "objects": rows, "message": ""}
        return {
            "status": "partial",
            "objects": rows,
            "message": "First 50 only. Inspect remaining objects in NX.",
        }
    out = {"connected": True, "work_part": part is not None}
    if method == "nx_status":
        out["work_pid"] = os.getpid()
        tag = getattr(part, "Tag", None)
        out["work_id"] = str(tag) if tag is not None else None
    if method == "nx_part_info" and part is not None:
        out["body_count"] = sum(1 for _ in part.Bodies)
        out["feature_count"] = sum(1 for _ in part.Features)
    return out


def main():
    import importlib.util

    import NXOpen

    file = Path(__file__).resolve().with_name("channel.py")
    spec = importlib.util.spec_from_file_location("nxak2_channel", str(file))
    bridge = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(bridge)
    session = NXOpen.Session.GetSession()
    spec = importlib.util.spec_from_file_location(
        "nxak2_engineering", str(file.with_name("engineering.py"))
    )
    engineering = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(engineering)

    def dispatch(method):
        if method in (
            "nx_live_capabilities",
            "nx_list_planes",
            "nx_list_attributes",
            "nx_motion_status",
            "nx_motion_preflight",
        ) or method.startswith("nx_tree:"):
            import NXOpen.UF

            return engineering.read(NXOpen, session, method)
        extra = method in (
            "nx_sheet_bodies",
            "nx_expressions",
            "nx_expression_values",
            "nx_list_drafting_views",
            "nx_list_dimensions",
        ) or method.startswith(("nx_list_faces:", "nx_params:", "nx_dimensions:"))
        production = method == "nx_list_annotations" or method.startswith("query:")
        if (
            production
            or extra
            or method == "nx_measure"
            or method.startswith("nx_list_edges:")
        ):
            import NXOpen.UF

            source = file.with_name("solid_ops.py")
            module_spec = importlib.util.spec_from_file_location(
                "nxak2_geometry", str(source)
            )
            ops = importlib.util.module_from_spec(module_spec)
            module_spec.loader.exec_module(ops)
            if extra or production:
                spec = importlib.util.spec_from_file_location(
                    "nxak2_workshop",
                    str(
                        file.with_name("production.py" if production else "workshop.py")
                    ),
                )
                module = importlib.util.module_from_spec(spec)
                spec.loader.exec_module(module)
                if method == "nx_list_drafting_views":
                    import NXOpen.Drawings
                if method.startswith("nx_dimensions:"):
                    import NXOpen.Features
                    import NXOpen.GeometricUtilities
                if production and method.startswith("query:"):
                    import json

                    if json.loads(method[6:]).get("op") == "interference":
                        import NXOpen.GeometricAnalysis
                return module.read(ops, NXOpen, session, method)
            return ops.inspect(NXOpen, session, method)
        return inspect_session(session, method)

    bridge.host(
        bridge.state_path("default"),
        dispatch,
        seconds=30,
        installation_id=engineering.installation_id(),
    )


if __name__ == "__main__":
    main()
