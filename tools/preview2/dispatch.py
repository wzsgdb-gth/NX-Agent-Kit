"""03.6 Two-phase local dispatch. One intent, one target, no fallback."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import batch
import batch_audit
import bridge_probe
import build
import compat_inventory
import front
import plan
import route_plan
import route_target
import runner_path
import measure_background
from measure_background import _local, _snapshot


def reject(error):
    return {"protocol": "nxak.dispatch/1", "status": "rejected", "error": error,
            "retry_allowed": False}


def installation(root, engine):
    if root is None:
        chosen, _, conflict = bridge_probe.detect(None)
        if not chosen or conflict:
            raise ValueError("choose_installation")
        root = chosen["root"]
    root = Path(root)
    _local(root)
    if engine not in ("foreground", "background"):
        raise ValueError("unknown_engine")
    # Re-scan even an explicitly selected path. NX updates can replace Python
    # bindings, embedded libraries or managed assemblies without moving the root.
    inventory, = compat_inventory.scan([root])
    fingerprint = inventory["fingerprint"]
    if (Path(inventory["root"]) != root or type(fingerprint) is not str
            or not re.fullmatch("[0-9a-f]{64}", fingerprint)
            or (engine == "background" and inventory["runner_present"] is not True)):
        raise ValueError("check_installation")
    files = [name + "/ugraf.exe" for name in ("NXBIN", "UGII")
             if (root / name / "ugraf.exe").exists()]
    if not files:
        raise ValueError("check_installation")
    if engine == "background":
        files.append(runner_path.select(root).relative_to(root).as_posix())
    for folder in ("NXBIN", "UGII"):
        for name in ("NXOpen.dll", "NXOpen.Utilities.dll", "NXOpen.UF.dll"):
            relative = folder + "/managed/" + name
            if (root / relative).exists():
                files.append(relative)
    # Bind the implementation as well as the NX runtime across the two CLI calls.
    runtime = {name: _snapshot(root / name)[-1] for name in files}
    runtime["inventory_fingerprint"] = fingerprint
    runtime["discovery"] = _snapshot(compat_inventory.SCRIPT)[-1]
    names = ["dispatch", "route_plan", "prepare", "plan", "plan_receipt", "flange_spec", "shaft_spec",
             "flange_steps", "hole_check", "engine_views", "measure_background",
             "compat_inventory", "bridge_probe", "batch_plan", "runner_path"]
    if engine == "background":
        names.extend(["build", "batch", "batch_audit", "build_journal",
                      "measure_journal"])
        runtime["v2/solid_ops.py"] = _snapshot(front.BASE / "v2/solid_ops.py")[-1]
    else:
        names.extend(["front", "front_checks", "route_target"])
        for name in ("p9/client.py", "p9/build.ps1", "p9/Writer.cs", "p9/NxModel.cs",
                     "p9/Plugin.cs", "p9/TestHost.cs", "resident/Bridge.cs", "resident/session.py",
                     "channel.py", "doctor.py", "engineering.py", "recovery.py", "core_recovery.py"):
            runtime[name] = _snapshot(front.BASE / "v2" / name)[-1]
    for name in names:
        runtime[name] = _snapshot(HERE / (name + ".py"))[-1]
    return root, runtime


def dispatch(raw, intent, root=None, *, output=None, profile=None, approval=None, preview_key=None):
    pins = {}
    if preview_key is not None:
        try:
            front.validate_preview_key(preview_key)
        except ValueError:
            return reject("check_preview_key")
        if intent != "preview":
            return reject("check_preview_key")
        pins["preview_key"] = preview_key
    try:
        route = route_plan.resolve(raw, intent)
        grouped = plan.plan_receipt.parse(raw)["protocol"] == "nxak.batch/1"
    except ValueError:
        return reject("check_plan_and_intent")
    try:
        root, files = installation(root, route["engine"])
    except Exception:
        return reject("check_installation")
    result = {**route, "protocol": "nxak.dispatch/1", "root": str(root),
              "batch": grouped, "retry_allowed": False, "error": None}
    binding = {"files": files, "source": hashlib.sha256(raw).hexdigest()}
    if intent == "preview":
        if output is not None:
            return reject("preview_has_no_output")
        try:
            if "segments" in route["params_mm"][0]:
                writer, current = route_target.select_front(root, profile, shaft=True, **pins)
            else:
                writer, current = route_target.select_front(root, profile, **pins)
            binding.update(profile=writer.profile, status=current)
            result.update(pid=current["session_pid"], sequence=current["seq"], **pins)
        except Exception:
            return reject("select_authorized_preview_session")
    else:
        if profile is not None or output is None:
            return reject("choose_new_directory_without_profile")
        try:
            output = Path(output)
            _local(output.parent)
            if (not output.parent.is_dir() or not output.name or ":" in output.name
                    or output.name.endswith((" ", ".")) or os.path.lexists(output)):
                raise ValueError("invalid output")
            identity = output.parent.stat()
            binding["parent"] = [identity.st_dev, identity.st_ino]
            result["output"] = str(output)
        except (OSError, RuntimeError, TypeError, ValueError):
            return reject("choose_new_directory")
    encoded = json.dumps([result, binding], allow_nan=False, sort_keys=True).encode()
    result["fingerprint"] = hashlib.sha256(encoded).hexdigest()
    if approval is None:
        return {**result, "status": "prepared"}
    if type(approval) is not str or approval != result["fingerprint"]:
        return reject("approval_mismatch")
    uncertain = {**result, "status": "uncertain", "error": "inspect_target_do_not_replay"}
    try:
        if intent == "preview":
            reply = front.preview(raw, writer, allow_preview=True, expected_status=current)
            success = "rolled_back"
        else:
            with measure_background.pinned_runner(root) as (exe, stamp):
                if files.get(exe.relative_to(root).as_posix()) != stamp[-1]:
                    return reject("check_installation")
                if grouped:
                    reply = batch.run(raw, root, output, allow_write=True)
                else:
                    reply = build.build(raw, root, output, allow_write=True)
            success = "verified"
        status = reply["status"]
        if reply.get("engine") != route["engine"] or reply.get("retry_allowed") is not False:
            return uncertain
        if status == success:
            if intent == "preview":
                if (reply["request_id"] != route["request_ids"][0] or reply["seq"] != current["seq"]
                        or reply["changes"] != [] or not reply["measured"] or reply["error"] is not None):
                    return uncertain
            elif grouped:
                if batch.audit(output) != reply:
                    return uncertain
            else:
                batch_audit.verify_item(output, raw, reply)
        elif status not in ("uncertain", "rejected") and not (grouped and status == "stopped"):
            return uncertain
        return {**result, "status": status, "error": reply["error"], "receipt": reply}
    except Exception:
        return uncertain


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("intent", choices=("preview", "create"))
    cli.add_argument("source")
    cli.add_argument("--root", type=Path)
    cli.add_argument("--profile")
    cli.add_argument("--preview-key")
    cli.add_argument("--output", type=Path)
    cli.add_argument("--approve", help="explicit approval of this inspected target fingerprint")
    args = cli.parse_args()
    try:
        raw = plan.read_source(args.source)
    except OSError:
        result = reject("check_input_file")
    else:
        result = dispatch(raw, args.intent, args.root, output=args.output,
                          profile=args.profile, approval=args.approve, preview_key=args.preview_key)
    print(json.dumps(result, allow_nan=False))
    return {"rejected": 2, "uncertain": 3, "stopped": 4}.get(result["status"], 0)


if __name__ == "__main__":
    sys.exit(main())
