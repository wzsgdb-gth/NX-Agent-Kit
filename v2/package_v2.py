"""Build and check the V2 trial ZIP. Requires only Python 3.12 stdlib."""

import argparse
import hashlib
import io
import os
import stat
import zipfile
from pathlib import Path

# Keep an explicit list in source control. Never add files by walking a checkout.
V2_FILES = [
    "core_bundle.py",
    "core_check.py",
    "CORE_BUNDLE.md",
    "tests/test_core_bundle.py",
    "tests/test_core_flow.py",
    "tests/test_package_subset.py",
    "CORE_PLAN.md",
    "CORE_UPGRADE.md",
    "release_scope.py", "tests/test_release_scope.py",
    "core_migration.py", "migration_schema.py", "tests/test_migration_schema.py",
    "tests/test_core_migration.py",
    "CORE_CONTRACT.md",
    "CORE_RECOVERY.md",
    "CORE_VERSIONS.md",
    "core_contract.py",
    "core_recovery.py",
    "core_versions.py",
    "core_launch.py",
    "core_gate.py",
    "tests/test_core_contract.py",
    "tests/test_core_recovery.py",
    "tests/test_core_versions.py",
    "tests/test_core_gate.py",
    "AUTHORIZED.md",
    "BACKGROUND.md",
    "BACKGROUND_BATCH.md",
    "BINDING_REPAIR.md",
    "EXECUTION_MODES.md",
    "EXTENSIONS.md",
    "FIRST_RUN.md",
    "LOCAL_ADAPTERS.md",
    "MANAGER.md",
    "MIGRATION.md",
    "NX1872_ACCEPTANCE.md",
    "PACKAGING.md",
    "PLUGIN_SDK.md",
    "PLUGINS.md",
    "plugins.py",
    "bundle_cli.py",
    "plugin_bundle.py",
    "plugin_check.py",
    "tests/test_plugin_bundle.py",
    "tests/test_plugin_suite.py",
    "tests/test_plugins.py",
    "tests/test_plugins_live.py",
    "PROVENANCE.md",
    "README.md",
    "ROADMAP.md",
    "START.md",
    "Start-V2.cmd",
    "VALIDATION_REPORT.md",
    "acceptance.py",
    "adapt.py",
    "dc_mcp.py",
    "tests/test_dc_mcp.py",
    "tests/test_discovery.py",
    "nx_profile_candidate.py",
    "tests/test_nx_profile_candidate.py",
    "PROFILE_CANDIDATE.md",
    "nx_capability_plan.py",
    "tests/test_nx_capability_plan.py",
    "tests/test_version_route.py",
    "api_diagnostics.py",
    "authorized_journal.py",
    "background.py",
    "RUNTIME774.md", "runtime774.py", "csharp774.py", "Box774.cs", "Native774.cs", "Sketch774.cs", "Pattern774.cs", "Bearing774.cs", "Pulley774.cs",
    "tests/test_runtime774.py", "tests/test_csharp774.py",
    "tests/test_python774.py", "tests/test_channel774.py",
    "background_batch.py",
    "background_journal.py",
    "auto_setup69.py",
    "compat_drawing773.py",
    "compat_control773.py",
    "compat_motion773.py",
    "tests/test_compat_drawing773.py",
    "tests/test_compat_control773.py",
    "tests/test_compat_motion773.py",
    "model_extensions773.py", "service_probe773.py",
    "tests/test_model_extensions773.py", "tests/test_service_probe773.py",
    "skills/nxak-modeling/SKILL.md",
    "tests/test_auto_setup69.py",
    "job_ledger69.py",
    "background_shapes.py",
    "family70.py",
    "bearing703.py",
    "edit703.py",
    "nodes703.py",
    "part_copy703.py",
    "part_journal703.py",
    "pattern703.py",
    "sketch703.py",
    "examples/native-parts703.json",
    "NATIVE703.md",
    "tests/test_bearing703.py",
    "tests/test_edit703.py",
    "tests/test_nodes703.py",
    "tests/test_part_copy703.py",
    "tests/test_pattern703.py",
    "tests/test_sketch703.py",
    "kart_live.py",
    "kart_mcp.py",
    "kart_body.py",
    "kart_detail.py",
    "kart_engine.py",
    "feature_plan.py",
    "tests/test_kart770.py",
    "drawing771.py",
    "angled775.py",
    "tests/test_recovery775.py",
    "tests/test_recover_job775.py",
    "tests/test_multifix775.py",
    "recovery775.py",
    "recover_job775.py",
    "multifix775.py",
    "examples/spatial775.json",
    "tests/test_edge_views775.py",
    "tests/test_edge775.py",
    "tests/test_freeform775.py",
    "tests/test_spatial775.py",
    "freeform775.py",
    "edge775.py",
    "drawing_loop775.py",
    "contour775.py",
    "surface775.py",
    "drawing_review775.py",
    "levels776.py",
    "radial_plan776.py",
    "radial_repair776.py",
    "radial_verify776.py",
    "compound_drawing776.py",
    "views775.py",
    "tests/test_angled775.py",
    "tests/test_drawing_loop775.py",
    "tests/test_contour775.py",
    "tests/test_surface775.py",
    "tests/test_drawing_review775.py",
    "tests/test_levels776.py",
    "tests/test_radial_plan776.py",
    "tests/test_radial_repair776.py",
    "tests/test_radial_verify776.py",
    "tests/test_compound_drawing776.py",
    "tests/test_views775.py",
    "examples/angled775.json",
    "examples/mixed775.json",
    "drawing_background775.py",
    "drawing_live771.py",
    "drawing_mcp771.py",
    "drawing_repair775.py",
    "drawing_verify775.py",
    "drawing_client771.py",
    "chains771.py",
    "holes771.py",
    "conflicts771.py",
    "repair771.py",
    "step_retry771.py",
    "examples/checked-fork771.json",
    "examples/checked-mount771.json",
    "tests/test_chains771.py",
    "tests/test_conflicts771.py",
    "tests/test_repair771.py",
    "tests/test_step_retry771.py",
    "tests/test_holes771.py",
    "tests/test_checked_plan771.py",
    "plan771.py",
    "operations771.py",
    "DRAWING771.md",
    "examples/drawing771.json",
    "tests/test_drawing771.py",
    "tests/test_drawing_live771.py",
    "tests/test_drawing_repair775.py",
    "tests/test_drawing_verify775.py",
    "tests/test_operations771.py",
    "tests/test_plan771.py",
    "KART770.md",
    "native702.py",
    "NATIVE702.md",
    "examples/native-hub.json",
    "examples/native-shaft.json",
    "examples/complex-parts702.json",
    "tests/test_native702.py",
    "tests/test_complex_parts702.py",
    "parametric70.py",
    "examples/parametric-parts.json",
    "examples/hub-variants.json",
    "PARAMETRIC.md",
    "tests/test_family70.py",
    "tests/test_parametric70.py",
    "tests/test_parametric_parts70.py",
    "tests/test_parametric_route70.py",
    "compound69.py",
    "COMPOUND.md",
    "tests/test_compound69.py",
    "examples/compound-parts.json",
    "binding_repair.py",
    "binding_trial.py",
    "signature_journal.py",
    "manager_check.py",
    "local_check.py",
    "LOCAL_CHECK.md",
    "examples/serial-parts.json",
    "examples/stop-parts.json",
    "tests/test_acceptance_docs.py",
    "tests/test_probe.py",
    "tests/test_binding_trial.py",
    "tests/test_signature_journal.py",
    "tests/test_manager_check.py",
    "tests/test_local_check.py",
    "bootstrap.py",
    "box_journal.py",
    "catalog.py",
    "reference776.py",
    "uf_index776.py",
    "py_index776.py",
    "channel.py",
    "compat.py",
    "doctor.py",
    "draft_solver.py",
    "engineering.py",
    "engineering_tools.py",
    "examples/profile-parts.json",
    "execution_modes.py",
    "extensions.py",
    "gui.py",
    "guide.py",
    "local_adapters.py",
    "community_review.py",
    "community_upload.py",
    "community_wizard.py",
    "tests/test_community_wizard.py",
    "tests/test_community_review.py",
    "tests/test_community_upload.py",
    "manager.py",
    "motion.py",
    "nxak2_journal.py",
    "p9/NxModel.cs",
    "p9/Plugin.cs",
    "p9/README.md",
    "p9/TestHost.cs",
    "p9/Writer.cs",
    "p9/acceptance.py",
    "p9/build.ps1",
    "p9/client.py",
    "p9/bore.py",
    "p9/bore_fixture.py",
    "p9/intent.py",
    "p9/plane.py",
    "p9/chamfer_journal.py",
    "p9/edge_analysis.py",
    "p9/check_topology.py",
    "p9/faults.py",
    "p9/fingerprint.py",
    "p9/inspect_job.py",
    "p9/selection.py",
    "p9/topology_journal.py",
    "p9/topology_schema.py",
    "p9/test-nx.ps1",
    "package_v2.py",
    "planning.py",
    "planners.py", "planner_mcp.py", "optional_mcp.py",
    "PLANNERS.md",
    "tests/test_planners.py",
    "tests/test_planners_live.py",
    "plugin_sdk.py",
    "preview_journal.py",
    "preview_ready.py",
    "preview_build.py",
    "agent_local.py",
    "preview_release.py",
    "preview_history.py",
    "model_review.py",
    "agent_background.py",
    "agent_store.py",
    "tests/test_agent_local.py",
    "tests/test_preview_release.py",
    "tests/test_preview_history.py",
    "tests/test_model_review.py",
    "tests/test_agent_background.py",
    "tests/test_agent_store.py",
    "bridge_repair.py",
    "bridge_lock.py",
    "bridge_slots.py",
    "tests/test_bridge_repair.py",
    "tests/test_bridge_lock.py",
    "tests/test_bridge_slots.py",
    "bridge_doctor.py",
    "bridge_cache.py",
    "bridge_registrations.py",
    "bridge_heartbeat.py",
    "tests/test_bridge_doctor.py",
    "tests/test_bridge_cache.py",
    "tests/test_bridge_registrations.py",
    "tests/test_bridge_heartbeat.py",
    "adapt_local.py",
    "background_route.py",
    "session_route.py",
    "readonly_ready.py",
    "tests/test_adapt_local.py",
    "tests/test_background_route.py",
    "tests/test_session_route.py",
    "tests/test_readonly_ready.py",
    "machine_plan.py",
    "measure.py", "solid_compare.py", "tests/test_solid_compare.py",
    "MEASURE.md",
    "nx_process.py",
    "solid_capture.py", "part_inspect.py", "tests/test_part_inspect.py",
    "solid_journal.py",
    "tests/test_part_measure.py",
    "tests/test_solid_capture.py",
    "tests/test_nx_process.py",
    "background_binding.py",
    "history_sources.py",
    "history_binding.py",
    "history_review.py",
    "tests/test_history_sources.py",
    "tests/test_history_binding.py",
    "tests/test_history_review.py",
    "background_ready.py",
    "background_progress.py",
    "BACKGROUND_READY.md",
    "tests/test_background_binding.py",
    "tests/test_background_progress.py",
    "tests/test_background_ready.py",
    "tests/test_machine_evidence.py",
    "MACHINE_PLAN.md",
    "tests/test_preview_ready.py",
    "tests/test_preview_build.py",
    "tests/test_machine_plan.py",
    "probe.py",
    "production.py",
    "production_tools.py",
    "provenance.py",
    "recovery.py",
    "requirements.txt",
    "FRONT_CHECK.md",
    "resident/lifecycle.py",
    "tests/test_lifecycle.py",
    "tests/test_front_suite.py",
    "model.py",
    "MODEL.md",
    "dispatch_receipt.py",
    "tests/test_model.py",
    "tests/test_model_shaft.py",
    "tests/test_dispatch_receipt.py",
    "tests/test_dispatch_suite.py",
    "bridge_inventory.py",
    "resident/build_key.py",
    "resident/candidates.py",
    "resident/observations.py",
    "tests/test_bridge_inventory.py",
    "tests/test_build_key.py",
    "tests/test_candidates.py",
    "tests/test_observations.py",
    "bridge_check.py",
    "BRIDGE_CHECK.md",
    "resident/target.py",
    "tests/test_bridge_check.py",
    "tests/test_resident_target.py",
    "resident/Bridge.cs",
    "resident/NxPlugin.cs",
    "resident/Offline.cs",
    "resident/README.md",
    "resident/client.py",
    "resident/session.py",
    "resource_index.py",
    "scripts.py",
    "serve.py",
    "release_mcp.py",
    "tests/test_release_mcp.py",
    "workbuddy_api.py",
    "workbuddy_inspect.py",
    "workbuddy_shapes.py",
    "workbuddy_edit.py",
    "workbuddy_multi.py",
    "workbuddy_copy.py",
    "workbuddy_mirror66.py",
    "workbuddy_hole66.py",
    "workbuddy_pattern66.py",
    "loader68.py",
    "model_route68.py",
    "tests/test_loader68.py",
    "tests/test_model_route68.py",
    "live_agent68.py",
    "bridge_connect68.py",
    "session_switch68.py",
    "tests/test_live_agent68.py",
    "tests/test_bridge_connect68.py",
    "tests/test_session_switch68.py",
    "bridge_assist68.py",
    "bridge_route68.py",
    "tests/test_bridge_assist68.py",
    "tests/test_bridge_route68.py",
    "tests/test_recovery68.py",
    "tests/test_pulley68.py",
    "workbuddy_cut66.py",
    "workbuddy_profile663.py",
    "workbuddy_pulley663.py",
    "workbuddy_shell663.py",
    "tests/test_workbuddy_profile663.py",
    "tests/test_workbuddy_pulley663.py",
    "tests/test_workbuddy_shell663.py",
    "tests/test_rollback663.py",
    "workbuddy_surface66.py",
    "sketch_constraints66.py",
    "tests/test_workbuddy_cut66.py",
    "tests/test_pattern_cut66.py",
    "tests/test_sketch_constraints66.py",
    "tests/test_workbuddy_surface66.py",
    "tests/test_workbuddy_mirror66.py",
    "tests/test_shapes66.py",
    "tests/test_workbuddy_pattern66.py",
    "workbuddy_display.py",
    "workbuddy_attribute.py",
    "workbuddy_selection.py",
    "workbuddy_direct.py",
    "workbuddy_datum.py",
    "workbuddy_fillet.py",
    "tests/test_workbuddy_fillet.py",
    "workbuddy_outputs.py",
    "tests/test_workbuddy_outputs.py",
    "workbuddy_drawing.py",
    "tests/test_workbuddy_drawing.py",
    "workbuddy_exchange.py",
    "tests/test_workbuddy_exchange.py",
    "workbuddy_shell.py",
    "tests/test_workbuddy_shell.py",
    "tests/test_shell.py",
    "workbuddy_parameters.py",
    "tests/test_workbuddy_parameters.py",
    "tests/test_dimensions.py",
    "tests/test_workbuddy_direct.py",
    "tests/test_workbuddy_datum.py",
    "tests/test_workbuddy_display.py",
    "tests/test_workbuddy_attribute.py",
    "tests/test_workbuddy_copy.py",
    "tests/test_workbuddy_multi.py",
    "workbuddy_queries.py",
    "tests/test_workbuddy_edit.py",
    "tests/test_workbuddy_queries.py",
    "tests/test_workbuddy_inspect.py",
    "tests/test_workbuddy_shapes.py",
    "workbuddy_sketch.py",
    "tests/test_workbuddy_sketch.py",
    "workbuddy_runtime.py",
    "tests/test_workbuddy_api.py",
    "tests/test_reference776.py",
    "tests/test_py_index776.py",
    "tests/test_uf_index776.py",
    "tests/test_journal_policy776.py",
    "journal_policy776.py",
    "journal_mcp776.py",
    "drawing_receipt776.py",
    "tests/test_drawing_receipt776.py",
    "operation_info776.py",
    "tests/test_operation_info776.py",
    "sew776.py",
    "tests/test_sew776.py",
    "sew_plan776.py",
    "tests/test_sew_plan776.py",
    "bridge_sheet776.py",
    "tests/test_bridge_sheet776.py",
    "coons_sheet776.py",
    "tests/test_coons_sheet776.py",
    "revolve_sheet776.py",
    "tests/test_revolve_sheet776.py",
    "ruled_sheet776.py",
    "tests/test_ruled_sheet776.py",
    "projection776.py",
    "tests/test_projection776.py",
    "section_matrix776.py",
    "tests/test_section_matrix776.py",
    "blind_reference776.py",
    "blind_evidence776.py",
    "tests/test_blind_reference776.py",
    "section_compare776.py",
    "tests/test_section_compare776.py",
    "trim776.py",
    "tests/test_trim776.py",
    "thicken776.py",
    "tests/test_thicken776.py",
    "section_probe776.py",
    "tests/test_section_probe776.py",
    "delete_face776.py",
    "tests/test_delete_face776.py",
    "surface776.py",
    "tests/test_surface776.py",
    "surface_tools776.py",
    "tests/test_surface_tools776.py",
    "continuity776.py",
    "tests/test_continuity776.py",
    "spring776.py",
    "tests/test_spring776.py",
    "direct_edit776.py",
    "tests/test_direct_edit776.py",
    "live_compound776.py",
    "tests/test_live_compound776.py",
    "compound_front776.py",
    "tests/test_compound_front776.py",
    "loft776.py",
    "tests/test_loft776.py",
    "path_sweep776.py",
    "tests/test_path_sweep776.py",
    "outline776.py",
    "tests/test_outline776.py",
    "internal_thread776.py",
    "tests/test_internal_thread776.py",
    "constrained776.py",
    "tests/test_constrained776.py",
    "BLIND776.md",
    "helix_ops776.py",
    "tests/test_helix_ops776.py",
    "face_blend776.py",
    "tests/test_face_blend776.py",
    "blind776.py",
    "tests/test_blind776.py",
    "program776.py",
    "tests/test_program776.py",
    "blend_ops776.py",
    "tests/test_blend_ops776.py",
    "journal_probe776.py",
    "tests/test_journal_probe776.py",
    "csharp_compile776.py",
    "tests/test_csharp_compile776.py",
    "section776.py",
    "tests/test_section776.py",
    "draft_ops776.py",
    "tests/test_draft_ops776.py",
    "thread_ops776.py",
    "tests/test_thread_ops776.py",
    "profile_ops776.py",
    "tests/test_profile_ops776.py",
    "shell_ops776.py",
    "tests/test_shell_ops776.py",
    "journal_review776.py",
    "journal_compile776.py",
    "tests/test_journal_mcp776.py",
    "tests/test_journal_review776.py",
    "tests/test_journal_compile776.py",
    "journal_isolation776.py",
    "tests/test_journal_isolation776.py",
    "tests/test_workbuddy_runtime.py",
    "solid_ops.py",
    "solid_tools.py",
    "task_journal.py",
    "task_tools.py",
    "tests/test_acceptance.py",
    "tests/test_adapt.py",
    "tests/test_api_diagnostics.py",
    "tests/test_authorized_journal.py",
    "tests/test_background_batch.py",
    "tests/test_background_shapes.py",
    "tests/test_binding_repair.py",
    "tests/test_bootstrap.py",
    "tests/test_compat.py",
    "tests/test_complex_background.py",
    "tests/test_core.py",
    "tests/test_doctor.py",
    "tests/test_execution_modes.py",
    "tests/test_extensions.py",
    "tests/test_local_adapters.py",
    "tests/test_manager.py",
    "tests/test_migration.py",
    "tests/test_motion.py",
    "tests/test_optional.py",
    "tests/test_fingerprint.py",
    "tests/test_inspect_job.py",
    "tests/test_selection.py",
    "tests/test_topology_schema.py",
    "tests/test_bore.py",
    "tests/test_intent.py",
    "tests/test_plane.py",
    "tests/test_edge_analysis.py",
    "tests/test_chamfer_preview.py",
    "tests/test_p9.py",
    "tests/test_package_v2.py",
    "tests/test_plugin_sdk.py",
    "tests/test_production.py",
    "tests/test_profile_examples.py",
    "tests/test_provenance.py",
    "tests/test_recovery.py",
    "tests/test_resident.py",
    "tests/test_resident_session.py",
    "tests/test_resource_budget.py",
    "tests/test_solids.py",
    "tests/test_tasks.py",
    "tests/test_validation_report.py",
    "tests/test_workshop.py",
    "validation_report.py",
    "workshop.py",
    "workshop_tools.py",
]
PLUGIN_TESTS = (
    "skill_format", "skill_store", "skill_host", "skill_live",
    "mcp_format", "mcp_store", "mcp_worker", "mcp_job", "mcp_sandbox", "mcp_live", "grant_policy",
)
DISPATCH_TESTS = (
    "shaft_spec", "shaft_build", "shaft_front", "verify_front", "runner_path", "compat_inventory", "check_part",
    "dispatch", "route_plan", "route_target", "front", "front_checks", "build",
    "batch", "batch_audit", "batch_control", "batch_plan", "measure_background", "reopen",
    "engine_views", "flange_steps", "hole_check", "plan", "plan_cli", "prepare",
)
HOT_FILES = (
    *("tools/hot-plugins/" + name for name in (
        "registry_admin.py", "snapshot_store.py", "suite_host.py", "grant_policy.py",
        "skill_store.py", "skill_format.py", "skill_admin.py", "skill_host.py",
        "mcp_store.py", "mcp_format.py", "mcp_admin.py", "mcp_host.py", "mcp_worker.py", "mcp_job.py", "mcp_sandbox.py",
        "SKILLS.md", "MCP.md", "sample-flange/skill.json", "sample-flange/SKILL.md",
        "sample-volume/plugin.json", "sample-volume/server.py",
    )),
    *("tools/hot-plugins/test_" + name + ".py" for name in PLUGIN_TESTS),
)
FILES = tuple(
    sorted(
        [
            "LICENSE",
            "LICENSE-GPL-3.0",
            "LICENSE-PERSONAL.md",
            "LICENSE-SCOPE.json",
            "THIRD_PARTY_NOTICES.md",
            *HOT_FILES,
            "tools/preview1_1/Discover-NX.ps1",
            "tools/preview7/nxak_contracts.py",
            "tools/preview7/solid_values.py",
            "tools/preview7/test_solid_values.py",
            *("tools/preview7/" + name + ".py" for name in (
                "roller_adapter", "sorting_adapter", "test_roller_adapter", "test_sorting_adapter",
                "shape_checks", "shape_probe", "solid_probe", "front_readback", "front_sequence",
                "audit_front", "audit_sessions", "test_shape_checks", "test_shape_probe",
                "test_solid_probe", "test_front_readback", "test_audit_front", "test_audit_sessions",
            )),
            *("tools/preview2/" + name for name in (
                "shaft_spec.py", "shaft.json", "mixed.json", "check_part.py", "verify_front.py",
                "PLAN.md", "flange.json", "flanges.json", "flange_inch.json",
                "dispatch.py", "route_plan.py", "route_target.py", "front.py", "front_checks.py",
                "batch.py", "batch_audit.py", "batch_plan.py", "build.py", "build_journal.py",
                "runner_path.py", "measure_background.py", "measure_journal.py", "engine_views.py", "flange_spec.py",
                "flange_steps.py", "hole_check.py", "plan.py", "plan_receipt.py", "prepare.py",
                "cylinder_fixture.py",
            )),
            *("tools/preview2/test_" + name + ".py" for name in DISPATCH_TESTS),
            "tools/preview2/bridge_probe.py",
            "tools/preview2/test_stamped.py",
            "tools/preview2/compat_inventory.py",

            *("v2/" + p for p in V2_FILES),
        ]
    )
)
MANIFEST = "SHA256SUMS"
FILE_LIMIT = 2 * 1024 * 1024
ARCHIVE_LIMIT = 16 * 1024 * 1024
ROOT = Path(__file__).resolve().parents[1]


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def regular(path, limit):
    meta = path.lstat()
    if (
        not stat.S_ISREG(meta.st_mode)
        or meta.st_nlink != 1
        or path.resolve() != path.absolute()
        or not 0 < meta.st_size <= limit
    ):
        raise ValueError("invalid, redirected or oversized file")
    with path.open("rb") as stream:
        data = stream.read(limit + 1)
    if len(data) != meta.st_size:
        raise ValueError("file changed during read")
    return data


def source_bytes(path):
    raw = regular(path, FILE_LIMIT)
    text = raw.decode("utf8")
    if "\x00" in text or not text.strip():
        raise ValueError("expected nonempty UTF-8 text")
    lf = text.replace("\r\n", "\n")
    if path.suffix == ".cmd":
        lf = lf.replace("\n", "\r\n")
    data = lf.encode("utf8")
    if len(data) > FILE_LIMIT:
        raise ValueError("oversized text")
    return data


def _check_files(files):
    """Accept only canonical, nonempty subsets of the full release manifest."""
    if (
        type(files) is not tuple
        or not 0 < len(files) <= len(FILES)
        or any(type(name) is not str for name in files)
        or any(left >= right for left, right in zip(files, files[1:]))
        or not set(files).issubset(FILES)
    ):
        raise ValueError("invalid package file selection")


def encode(payloads):
    return _encode(payloads, FILES)


def _encode(payloads, files):
    _check_files(files)
    manifest = "".join(f"{digest(payloads[name])}  {name}\n" for name in files).encode(
        "ascii"
    )
    stream = io.BytesIO()
    with zipfile.ZipFile(stream, "w", compression=zipfile.ZIP_STORED) as archive:
        for name in (*files, MANIFEST):
            info = zipfile.ZipInfo(name, date_time=(1980, 1, 1, 0, 0, 0))
            info.create_system = 3
            info.external_attr = (stat.S_IFREG | 0o644) << 16
            archive.writestr(info, manifest if name == MANIFEST else payloads[name])
    data = stream.getvalue()
    if len(data) > ARCHIVE_LIMIT:
        raise ValueError("archive too large")
    return data


def inspect_zip(data):
    return _inspect_zip(data, FILES)


def _inspect_zip(data, files):
    _check_files(files)
    # Exact member order rejects path traversal, Windows aliases, extras and duplicates.
    if len(data) > ARCHIVE_LIMIT:
        raise ValueError("archive too large")
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        entries = archive.infolist()
        if [e.orig_filename for e in entries] != [*files, MANIFEST]:
            raise ValueError("unexpected member path or order")
        payloads = {}
        size = 0
        for entry in entries:
            size += entry.file_size
            if (
                entry.filename != entry.orig_filename
                or entry.flag_bits != 0
                or entry.compress_type != zipfile.ZIP_STORED
                or entry.compress_size != entry.file_size
                or not 0 < entry.file_size <= FILE_LIMIT
                or size > ARCHIVE_LIMIT
                or not stat.S_ISREG(entry.external_attr >> 16)
            ):
                raise ValueError("unsafe member metadata")
            raw = archive.read(entry)
            if entry.filename != MANIFEST:
                payloads[entry.filename] = raw
    if _encode(payloads, files) != data:
        raise ValueError("manifest or ZIP layout mismatch")
    return {"files": len(payloads), "bytes": len(data), "sha256": digest(data)}


def checksum(path, data):
    if path.suffix != ".zip" or not path.stem or not path.name.isprintable():
        raise ValueError("expected .zip output")
    return f"{digest(data)}  {path.name}\n".encode()


def verify(path):
    return _verify(path, FILES)


def _verify(path, files):
    _check_files(files)
    path = Path(path)
    data = regular(path, ARCHIVE_LIMIT)
    if regular(path.with_suffix(".zip.sha256"), 2048) != checksum(path, data):
        raise ValueError("ZIP sidecar mismatch")
    return _inspect_zip(data, files)


def build(path, root=ROOT):
    return _build(path, root, FILES)


def _build(path, root, files):
    _check_files(files)
    path = Path(path)
    root = Path(root).resolve(strict=True)
    payloads = {}
    size = 0
    for name in files:
        raw = source_bytes(root / name)
        size += len(raw)
        if size > ARCHIVE_LIMIT:
            raise ValueError("input too large")
        payloads[name] = raw
    data = _encode(payloads, files)
    side = checksum(path, data)
    _inspect_zip(data, files)
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.parent.resolve() != path.parent.absolute():
        raise ValueError("redirected output directory")
    created = []
    try:
        for file, raw in ((path, data), (path.with_suffix(".zip.sha256"), side)):
            with file.open("xb") as stream:
                created.append(file)
                stream.write(raw)
        return _verify(path, files)
    except Exception:
        for file in created:
            file.unlink(missing_ok=True)
        raise


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("action", choices=("build", "verify"))
    cli.add_argument("zip", type=Path)
    args = cli.parse_args()
    try:
        path = Path(os.path.abspath(args.zip))
        info = (build if args.action == "build" else verify)(path)
    except FileExistsError:
        cli.exit(2, "output exists; choose a new ZIP filename\n")
    except FileNotFoundError as exc:
        cli.exit(2, f"missing required file: {Path(exc.filename).name}\n")
    except (OSError, ValueError, RuntimeError, zipfile.BadZipFile):
        cli.exit(
            2, "check the fixed file list, paths, ZIP contents and SHA-256 sidecar\n"
        )
    print(
        f"{info['files']} files + SHA256SUMS; {info['bytes']} bytes; SHA256 {info['sha256']}"
    )


if __name__ == "__main__":
    main()
