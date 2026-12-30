"""Build, test and install the fixed standard-library edition of NXAK."""
import argparse
import io
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import zipfile

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import package_v2 as pack
import core_versions as versions

# No inferred dependencies or directory scans. Keep SDK services, hot plugins,
# migration probes, old checkout and client settings out of this edition.
FILES = tuple(sorted([
    "LICENSE", "LICENSE-GPL-3.0", "THIRD_PARTY_NOTICES.md", "tools/preview1_1/Discover-NX.ps1",
    *("v2/" + name for name in """
        core_bundle.py core_check.py core_versions.py core_recovery.py package_v2.py
        CORE_BUNDLE.md CORE_RECOVERY.md MODEL.md MACHINE_PLAN.md BACKGROUND_READY.md
        BRIDGE_CHECK.md FRONT_CHECK.md MEASURE.md
        agent_local.py agent_background.py agent_store.py
        bridge_repair.py bridge_lock.py bridge_slots.py
        bridge_doctor.py bridge_cache.py bridge_registrations.py bridge_heartbeat.py
        adapt_local.py background_route.py session_route.py readonly_ready.py
        model.py dispatch_receipt.py machine_plan.py background_binding.py
        history_sources.py history_binding.py history_review.py
        background_ready.py background_progress.py measure.py solid_capture.py
        solid_journal.py nx_process.py solid_ops.py local_check.py binding_repair.py
        preview_build.py preview_ready.py bridge_check.py bridge_inventory.py
        recovery.py channel.py doctor.py engineering.py
        p9/client.py p9/build.ps1 p9/Writer.cs p9/Plugin.cs p9/NxModel.cs p9/TestHost.cs
        resident/Bridge.cs resident/NxPlugin.cs resident/session.py resident/lifecycle.py
        resident/build_key.py resident/candidates.py resident/observations.py resident/target.py
    """.split()),
    *("tools/preview2/" + name for name in """
        PLAN.md shaft.json mixed.json flange.json flanges.json flange_inch.json
        shaft_spec.py check_part.py dispatch.py route_plan.py route_target.py front.py
        front_checks.py batch.py batch_audit.py batch_plan.py build.py build_journal.py
        measure_background.py measure_journal.py engine_views.py flange_spec.py
        flange_steps.py hole_check.py plan.py plan_receipt.py prepare.py
        bridge_probe.py compat_inventory.py cylinder_fixture.py
    """.split()),
    *("tools/preview7/" + name for name in
      ("solid_probe.py", "solid_values.py", "measure.json", "test_solid_values.py")),
    *("v2/tests/test_" + name + ".py" for name in """
        history_sources history_binding history_review
        agent_local agent_background agent_store
        bridge_repair bridge_lock bridge_slots
        bridge_doctor bridge_cache bridge_registrations bridge_heartbeat
        adapt_local background_route session_route readonly_ready
        core_flow core_versions model model_shaft background_binding background_ready
        background_progress dispatch_receipt machine_plan machine_evidence preview_ready
        preview_build part_measure nx_process solid_capture
    """.split()),
]))


def payload(root):
    return pack._encode({name: pack.source_bytes(root / name) for name in FILES}, FILES)


def checked(path):
    info = pack._verify(path, FILES)
    data = pack.regular(path, pack.ARCHIVE_LIMIT)
    if pack.digest(data) != info["sha256"] or data != payload(pack.ROOT):
        raise ValueError("expected the exact trusted core sources")
    return data


def check_sources(root):
    data = payload(root)
    if data != payload(pack.ROOT):
        raise ValueError("core sources differ from the trusted checkout")
    return _run(data)


def _run(data):
    info = pack._inspect_zip(data, FILES)
    with TemporaryDirectory(prefix="nxak-core-") as tmp:
        work = Path(tmp).resolve()
        code, home = work / "package", work / "home"
        home.mkdir()
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            for name in FILES + (pack.MANIFEST,):
                file = code / name
                file.parent.mkdir(parents=True, exist_ok=True)
                with file.open("xb") as stream:
                    stream.write(archive.read(name))
        env = {k: v for k, v in os.environ.items() if k.upper() in {
            "SYSTEMROOT", "COMSPEC", "WINDIR", "SYSTEMDRIVE", "LANG", "PATHEXT"}}
        env.update(HOME=str(home), USERPROFILE=str(home), TEMP=str(home), TMP=str(home),
                   TMPDIR=str(home))
        proc = subprocess.run([sys.executable, "-I", "-S", "-B", "-X", "utf8", "core_check.py"],
                              cwd=code / "v2", env=env, capture_output=True, timeout=180,
                              stdin=subprocess.DEVNULL, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        if proc.returncode:
            raise RuntimeError("core checks failed: " + (proc.stderr or proc.stdout).decode(
                "utf8", errors="replace")[-800:])
        result = json.loads(proc.stdout, object_pairs_hook=versions._unique)
        if (result.get("status") != "passed" or type(result.get("total")) is not int
                or result["total"] < 1 or result.get("skipped") != 0
                or result.get("nx_started") is not False or payload(code) != data):
            raise ValueError("incomplete core gate")
        return dict(schema=1, edition="core", package_sha256=info["sha256"], files=len(FILES),
                    offline_passed=True, production_ready=False, v1_cutover=False, suite=result)


def install(store, path):
    data = checked(path)
    result = versions._install(store, path, FILES, expected=data)
    if result["package_sha256"] != pack.digest(data):
        raise ValueError("package changed during installation")
    return result


def activate(store, key, report):
    evidence = versions._json(report)
    if (pack.digest(payload(pack.ROOT)) != key or evidence.get("files") != len(FILES)
            or evidence.get("edition") != "core" or evidence.get("suite", {}).get("status") != "passed"
            or evidence["suite"].get("skipped") != 0 or evidence.get("package_sha256") != key):
        raise ValueError("expected core evidence")
    return versions.activate(store, key, report)


def main():
    cli = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    commands = cli.add_subparsers(dest="action", required=True)
    for action in ("build", "verify", "check", "install", "activate", "status", "rollback", "path"):
        sub = commands.add_parser(action, allow_abbrev=False)
        if action in ("build", "verify", "check", "install"):
            sub.add_argument("zip", type=Path)
        if action in ("check", "activate"):
            sub.add_argument("--report", type=Path, required=True)
        if action == "activate":
            sub.add_argument("key")
        if action in ("install", "activate", "status", "rollback", "path"):
            sub.add_argument("--store", type=Path, required=True)
    args = cli.parse_args()
    try:
        if hasattr(args, "store"):
            if not args.store.is_absolute():
                raise ValueError("expected an absolute local store")
            args.store = args.store / "nxak-core"
        if args.action == "build":
            result = pack._build(args.zip.absolute(), pack.ROOT, FILES)
        elif args.action == "verify":
            result = pack._verify(args.zip.absolute(), FILES)
        elif args.action == "check":
            if os.path.lexists(args.report):
                raise FileExistsError()
            result = _run(checked(args.zip.absolute()))
            with args.report.open("x", encoding="utf8") as stream:
                json.dump(result, stream, indent=2)
        elif args.action == "install":
            result = install(args.store, args.zip.absolute())
        elif args.action == "activate":
            result = activate(args.store, args.key, args.report.absolute())
        elif args.action == "path":
            result = dict(directory=str(versions.active_root(args.store)))
        elif args.action == "status":
            result = versions.status(args.store)
        else:
            result = versions.rollback(args.store)
    except (ValueError, KeyError, OSError, TypeError, AttributeError, RuntimeError,
            zipfile.BadZipFile, subprocess.SubprocessError) as exc:
        cli.exit(2, "Core operation refused: " + str(exc)[:850] + "\n")
    print(json.dumps(result, sort_keys=True))


if __name__ == "__main__":
    main()
