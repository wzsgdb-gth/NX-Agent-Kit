"""07.65: inventory V1 contracts and the distinct V2 routes. No service calls or client changes."""
import argparse
from collections import Counter
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
if __name__ == "__main__":
    sys.path.insert(0, str(HERE))

BASELINE = "737f48226b1d8f42544070336c515db58e9b355c82d76fa2b518fed5411de6f1"
# Pin both Git LF and Windows CRLF bytes without normalizing untrusted input.
BASELINE_LF = "eb51786b44a5693cf4b23eb6e078c486bc37ee2732f4cb364d90f022df0f480d"
BASELINE_DIGESTS = frozenset({BASELINE, BASELINE_LF})
JOBS = {"nx_background_" + k for k in ("submit", "status", "result")}
DISABLED = {"nx_batch", "nx_exec", "nx_gui_script", "nx_script_execute"}
UNCONFIRMED = set("""nx_create_projected_view nx_list_drawing_sheets nx_list_drafting_views
nx_list_dimensions nx_list_annotations nx_create_radius_dimension nx_delete_annotation nx_export_pdf
nx_create_roughness nx_create_title_block nx_create_note nx_create_diameter_dimension nx_update_views
nx_create_dimension""".split())
RISKS = {
    **dict.fromkeys(JOBS, "bind_connector_and_task_verify_saved_then_reopen"),
    **dict.fromkeys("nx_box nx_sphere nx_cone nx_cylinder nx_shaft nx_tube".split(),
                    "create_only_no_target"),
    **dict.fromkeys("nx_save nx_export nx_import".split(), "restricted_file_scope"),
    "nx_mirror_body": "temporary_body_tag_and_principal_planes_only",
    "nx_legacy_hole": "explicit_plate_target_and_vertical_cut_only",
    "nx_legacy_chamfer": "latest_opaque_edge_refs_one_solid",
    "nx_pattern": "vertical_through_subtraction_only_separate_plan_for_copies",
    "nx_loft": "ascending_circular_profiles_only",
    "nx_thicken": "one_sheet_full_surface_only",
    "nx_sketch_add_constraint": "explicit_local_draft_axis_rules_only",
    "nx_sketch_add_dimension": "explicit_local_draft_lengths_and_circles_only",
    "nx_vpulley": "reviewed_keyed_pulley_no_lightening_holes_or_auto_save",
    "nx_legacy_shell": "one_box_opening_only",
    "nx_legacy_extrude": "xy_polygon_create_only",
    "nx_legacy_revolve": "convex_xy_polygon_in_plane_axis_only",
    "nx_undo": "review_undo_scope",
    "nx_legacy_undo": "review_undo_scope",
}


def classify(name, default):
    if name in default:
        return "offline_default"
    if name in DISABLED:
        return "disabled_by_default"
    if name in UNCONFIRMED:
        return "handler_unconfirmed"
    if name == "nx_shell":
        return "probe_rejected"
    return "session_dependent"


def report(audit, default_names, runtime_matches, api_matches):
    if audit["catalog_sha256"] not in BASELINE_DIGESTS or len(audit["tools"]) != 126:
        raise ValueError("unexpected V1 baseline")
    if not default_names <= audit["tools"].keys() or len(default_names) != 7:
        raise ValueError("unexpected offline runtime")
    rows = {}
    for name, item in audit["tools"].items():
        paths = list(item["matching_paths"])
        if name in runtime_matches and "workbuddy_runtime" not in paths:
            paths.append("workbuddy_runtime")
        scope = classify(name, default_names)
        if scope == "offline_default":
            route = "offline_check" if name in runtime_matches else "default_input_gap"
        elif not paths:
            route = "review_input" if scope == "session_dependent" else "review_legacy_scope"
        else:
            route = "runtime_registered" if name in runtime_matches else "separate_route"
        rows[name] = dict(scope=scope, action=route, matching_inputs=paths,
                          input_gap=None if paths else item["remaining_reason"],
                          role=item["native_role"], semantic_review=RISKS.get(name))
    pending = [k for k, row in rows.items() if not row["matching_inputs"]]
    return dict(baseline_sha256=audit["catalog_sha256"], runtime_catalog=len(rows),
                offline_runtime_matches=sorted(default_names & runtime_matches),
                offline_api_matches=sorted(api_matches),
                matching_inputs=len(rows) - len(pending), unmatched_inputs=pending,
                scope_counts=dict(Counter(row["scope"] for row in rows.values())),
                actions=dict(Counter(row["action"] for row in rows.values())),
                tools=rows, behavior_verified=False, visibility_verified=False,
                cutover_allowed=False)


def run(catalog):
    import audit_workbuddy_inputs as audit
    from hashlib import sha256
    if catalog.stat().st_size > 4_194_304:
        raise ValueError("reconcile changed V1 catalog first")
    initial = sha256(catalog.read_bytes()).hexdigest()
    if initial not in BASELINE_DIGESTS:
        raise ValueError("reconcile changed V1 catalog first")
    inventory = audit.run(ROOT, catalog)
    import core_migration
    import migration_schema
    import workbuddy_api
    import workbuddy_runtime
    from verify_workbuddy import API, RUNTIME

    code = ROOT / "v2"
    if any(Path(module.__file__).resolve().parent != code for module in
           (workbuddy_api, workbuddy_runtime, migration_schema, core_migration)):
        raise ValueError("mixed package")
    source, digest = core_migration.read_catalog(catalog)
    if digest != initial or inventory["catalog_sha256"] != initial:
        raise ValueError("catalog changed")
    # No live discovery: the registry includes gated and hidden operations.
    runtime = audit.registered(workbuddy_runtime.create(
        code, live=True, inspect=True, model=True, edit=True, queries=True, constraints=True, legacy_model=True))
    api = audit.registered(workbuddy_api.create(code, code / "unused.sqlite"))

    def matches(old, actual):
        return {name for name in old.keys() & actual.keys()
                if migration_schema.compare(old[name], actual[name])["equal"]}

    if matches(RUNTIME, source) != set(RUNTIME):
        raise ValueError("offline baseline changed")
    return report(inventory, set(RUNTIME), matches(source, runtime), matches(API, api))


if __name__ == "__main__":
    cli = argparse.ArgumentParser(allow_abbrev=False, description=__doc__)
    cli.add_argument("--catalog", type=Path, default=ROOT / "docs/tools.json")
    cli.add_argument("--full", action="store_true")
    args = cli.parse_args()
    data = run(args.catalog)
    if not args.full:
        data.pop("tools")
    print(json.dumps(data, sort_keys=True))
    if len(data["offline_api_matches"]) != 7 or len(data["offline_runtime_matches"]) != 7:
        raise SystemExit(2)
