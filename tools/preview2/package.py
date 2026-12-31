"""Build the full preview or its standalone standard-library plan validator."""
import argparse
from pathlib import Path
import zipfile

root = Path(__file__).resolve().parents[2]
cli = argparse.ArgumentParser()
cli.add_argument("destination")
cli.add_argument("--core-only", action="store_true")
args = cli.parse_args()
files = ["LICENSE", "LICENSE-GPL-3.0", "LICENSE-PERSONAL.md", "LICENSE-SCOPE.json", "THIRD_PARTY_NOTICES.md"]
local = ["shaft_spec.py", "shaft.json", "test_shaft_spec.py", "hole_check.py", "test_hole_check.py", "plan.py", "flange_spec.py", "plan_receipt.py", "flange.json",
         "test_plan.py", "test_plan_cli.py", "PLAN.md", "prepare.py", "engine_views.py",
         "flange_steps.py", "test_prepare.py", "test_engine_views.py", "test_flange_steps.py"]
if not args.core_only:
    files += ["v2/nx_process.py", "v2/p9/client.py", "v2/p9/build.ps1", "v2/p9/Writer.cs", "v2/p9/NxModel.cs",
              "v2/p9/Plugin.cs", "v2/p9/TestHost.cs", "v2/solid_ops.py", "tools/preview1_1/Discover-NX.ps1", "v2/core_recovery.py", "v2/engineering.py",
              "v2/recovery.py", "v2/doctor.py", "v2/optional_mcp.py", "v2/channel.py", "v2/resident/session.py",
              "v2/resident/Bridge.cs", "v2/resident/NxPlugin.cs"]
    local += ["test_shaft_front.py", "test_shaft_build.py", "mixed.json", "matrix.py", "test_matrix.py", "compat_records.py", "test_compat_records.py",
              "compat_inventory.py", "test_compat_inventory.py", "compat_host.py", "test_compat_host.py",
              "check_part.py", "cylinder_fixture.py", "test_check_part.py", "dispatch.py", "route_plan.py", "route_target.py", "test_dispatch.py",
              "test_route_plan.py", "test_route_target.py", "front.py", "front_checks.py", "test_front.py", "test_front_checks.py", "verify_front.py",
              "batch.py", "batch_plan.py", "batch_audit.py", "flanges.json", "test_batch.py",
              "test_batch_plan.py", "test_batch_audit.py", "test_batch_control.py",
              "build.py", "build_journal.py", "test_build.py", "test_reopen.py", "flange_inch.json",
              "measure.py", "runner_path.py", "test_runner_path.py", "measure_background.py", "measure_journal.py",
              "test_measure.py", "test_measure_background.py", "experience.py",
              "test_experience.py", "repair.py", "remedies.py", "test_remedies.py",
              "test_repair.py", "test_records.py", "local_profile.py", "test_local_profile.py",
              "diagnose.py", "test_diagnose.py", "bridge_probe.py", "test_bridge_probe.py", "README.md"]
with zipfile.ZipFile(args.destination, "x", zipfile.ZIP_DEFLATED) as bundle:
    import json
    bundle.writestr("source-map.json", json.dumps({n: "tools/preview2/" + n for n in local}))
    for name in files:
        bundle.write(root / name, name)
    for name in local:
        bundle.write(Path(__file__).with_name(name), name)
