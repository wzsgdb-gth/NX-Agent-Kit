"""Discover one NX, stage a checked profile, or prepare a single-use read-only Journal."""
import argparse
import hashlib
from importlib.metadata import PackageNotFoundError, version as package_version
import json
import os
from pathlib import Path
import sys
import tempfile
import uuid

HERE = Path(__file__).resolve().parent
if __name__ == "__main__":
    sys.path.insert(0, str(HERE))

import nx_profile_candidate as profiles
import bridge_assist68
import loader68
import runtime774

route = profiles.route
FAILURES = loader68.bridge_doctor.ERRORS
FLAGS = dict(protocol="nxak.setup/1", nx_started=False, client_changed=False,
             execution_authorized=False, automatic_load=False, license_checked=False,
             connected=False, candidate_written=False, retry_allowed=False)


def _cache_options(store):
    if store is not None:
        yield "explicit", Path(store)
        return
    if os.environ.get("LOCALAPPDATA"):
        yield "local", Path(os.environ["LOCALAPPDATA"]) / "NXAK-Local"
    # Installer layout: <user-selected directory>/engine/v2 with its own sibling cache.
    package = HERE.parent
    if package.name.lower() == "engine" and package.parent != package.parent.parent:
        yield "package_sibling", package.parent / "bridge-cache"
    yield "home", Path.home() / ".nxak-bridge"
    # Only consider the standard per-user temporary location, never a shared temp root.
    for key in ("TEMP", "TMP"):
        parent = Path(os.environ.get(key, ""))
        if (parent.name.lower() == "temp" and parent.parent.name.lower() == "local"
                and parent.parent.parent.name.lower() == "appdata"):
            yield "user_temp", parent / "NXAK-Local"


def cache(rows, store=None, *, probe=False):
    """Do not replace redirected or corrupt caches. The bridge rechecks sealed slots."""
    rejected = []
    seen = set()
    for origin, path in _cache_options(store):
        if path in seen:
            continue
        seen.add(path)
        # Reserve space for the full build key, unique assembly and launch directory.
        if not str(path).isascii() or len(str(path)) > 80:
            rejected.append(dict(origin=origin, reason="use_short_ascii_path"))
            continue
        try:
            if (route.adapt._local_path(path) != path or ".." in path.parts or path == path.parent
                    or path.is_relative_to(loader68.agent_store.PACKAGE)
                    or any(path.is_relative_to(Path(r["root"])) for r in rows)):
                raise ValueError()
            if os.path.lexists(path):
                loader68.agent_store.resolve(path, rows, create=False)
            else:
                loader68.agent_store._check(path.parent)
            if any(route.adapt.installed(parent) for parent in [path, *path.parents]):
                raise ValueError()
            if probe:
                loader68.agent_store.resolve(path, rows, create=True)
                stamp = loader68.candidates._local(path)[:2]
                with tempfile.TemporaryFile(dir=path, mode="w+b") as test:
                    test.write(b"nxak")
                    test.flush()
                    test.seek(0)
                    if test.read() != b"nxak":
                        raise ValueError()
                if loader68.candidates._local(path)[:2] != stamp:
                    raise ValueError()
            return dict(path=str(path), origin=origin, write_verified=probe, rejected=rejected)
        except FAILURES:
            rejected.append(dict(origin=origin, reason="check_local_path_or_write_access"))
    return dict(path=None, write_verified=False, rejected=rejected)


def _bridge(row, rows, pid, store):
    roots = [Path(row["root"])]
    selected = bridge_assist68.run("readonly", roots, pid=pid)
    if selected["status"] != "selected":
        return dict(status=selected["status"], candidates=selected.get("candidates", []),
                    next_action="inspect_running_sessions_then_specify_pid")
    if Path(selected["installation"]["root"]) != roots[0]:
        raise ValueError("changed installation")
    proc = selected["process"]
    if loader68.bridge_registrations.snapshot(roots[0], proc["pid"]):
        return dict(status="registered", next_action="verify_existing_grant_do_not_reload")
    location = cache(rows, store, probe=True)
    if not location["path"]:
        return dict(status="cache_unavailable", cache=location, next_action="supply_short_local_ascii_store")
    opts = dict(pid=proc["pid"], fingerprint=selected["installation"]["fingerprint"])
    ready = bridge_assist68.run("readonly", roots, binding=selected["binding"],
                          store=Path(location["path"]), **opts)
    if (ready["status"] != "prepared" or ready["process"] != proc
            or ready["binding"] != selected["binding"]):
        raise ValueError("changed session")
    result = loader68.attach(roots, dict(ready, connected=False))
    args = loader68.bridge_connect68._args(selected, roots, location["path"], ready["artifact"]["dll_sha256"])
    return dict(status="prepared", cache=location, process=proc,
                cache_reused=not ready["artifact"]["created"],
                journal=result["journal"], journal_sha256=result["journal_sha256"],
                launch_window_seconds=result["launch_window_seconds"],
                next_action="run_journal_once_in_selected_nx_confirm_readonly_then_verify_and_release",
                after_consent_argv=[sys.executable, "-I", "-B", str(HERE / "agent_local.py"),
                                    "readonly", "--verify-and-release", *args])


def _destination(row, compact):
    token = hashlib.sha256(json.dumps([row["root"], row["build"], sys.executable,
                                       str(HERE), compact]).encode()).hexdigest()[:16]
    base = Path(os.environ.get("LOCALAPPDATA") or Path.home())
    return base / ("NXAK-Profile-" + token)


def setup(*, root=None, version=None, diagnose=False, prepare_readonly=False, pid=None,
          store=None, out=None, check=None, repair=None, compact=False, standard=False, without=(), packs=()):
    packs = sorted(set(packs))
    if packs and (not standard or set(packs) - set(profiles.PACKS)):
        raise ValueError("invalid modeling pack")
    without = sorted(set(without))
    if compact and standard or without and (not standard or set(without) - set(profiles.EXTENSIONS)):
        raise ValueError("invalid profile mode")
    if (sum(x is not None for x in [root, version]) > 1
            or sum([diagnose, prepare_readonly, check is not None, repair is not None]) > 1
            or (out is not None and (diagnose or prepare_readonly or check is not None))
            or (pid is not None and not prepare_readonly)
            or (store is not None and not (diagnose or prepare_readonly))):
        raise ValueError("incompatible setup modes")
    # Count installations before filtering capabilities. A broken second install
    # must not turn an ambiguous choice into an implicit selection.
    scan = route.plan(["background", "readonly", "preview", "api"], root=root, version=version, for_profile=True)
    rows = scan["candidates"]
    matched = [r for r in rows if r["version_match"]]
    try:
        sdk = package_version("mcp")
    except PackageNotFoundError:
        sdk = None
    reply = dict(FLAGS, installations=rows, compact=compact, mcp_version=sdk,
                 python_version=".".join(map(str, sys.version_info[:3])))
    if standard:
        reply.update(mode="standard", without=without, packs=packs)
    if len(matched) != 1:
        return dict(reply, status="ambiguous" if matched else "unavailable",
                    next_action="specify_exact_root" if rows else "supply_local_root")
    row, = matched
    if "installation" in row["missing"] or not row["build"]:
        return dict(reply, status="unavailable", next_action="check_installation_and_build")
    caps = {name: name not in row["missing"] for name in scan["required"]}
    reply.update(selected_root=row["root"], build=row["build"], capabilities=caps)
    reply["box_runtime"] = row.get("box_runtime") or runtime774.select(Path(row["root"]))
    if diagnose:
        return dict(reply, status="diagnosed", cache=cache(rows, store),
                    next_action="review_capabilities_then_stage_profile" if sdk else "check_external_python_and_mcp")
    if prepare_readonly:
        if not caps["readonly"]:
            return dict(reply, status="unavailable", next_action=row["missing"]["readonly"])
        try:
            reply.update(_bridge(row, rows, pid, store))
        except FAILURES:
            reply.update(status="rejected", next_action="recheck_session_and_cache_do_not_reload")
        return reply

    required = [name for name in ("background", "api", "readonly", "preview") if caps[name]]
    if not required:
        return dict(reply, status="unavailable", next_action="inspect_missing_inputs")
    if check is None and out is None:
        out = _destination(row, ["standard-773", without, packs] if standard else compact)
        if repair is not None:
            out = out.with_name(out.name + "-" + uuid.uuid4().hex[:12])
        elif os.path.lexists(out):
            check, out = out, None
    # Pin the selected build before delegating the recheck and MCP handshake.
    if route._candidate(Path(row["root"]), required).get("build") != row["build"]:
        return dict(reply, status="stale", next_action="rescan_changed_build")
    stage = profiles.candidate(required, root=Path(row["root"]), out=out, check=check, repair=repair, compact=compact,
                               standard=standard, without=without, packs=packs)
    if stage.get("build", row["build"]) != row["build"]:
        return dict(reply, status="stale", candidate_written=stage["candidate_written"],
                    next_action="rescan_changed_build")
    reply.update({k: stage[k] for k in ("status", "candidate_written", "servers", "profile",
                                         "differences", "verification", "jobs_home", "next_action") if k in stage})
    if reply["status"] == "drift":
        reply["repair_argv"] = [sys.executable, "-I", "-B", str(HERE / "auto_setup69.py"),
                                "--root", row["root"], "--repair", str(check)]
        if compact:
            reply["repair_argv"].append("--compact")
        if not standard and not compact:
            reply["repair_argv"].append("--base")
        if standard:
            reply["repair_argv"].append("--standard")
            for pack in packs:
                reply["repair_argv"].extend(["--with-pack", pack])
            for role in without:
                reply["repair_argv"].extend(["--without", role])
    if reply["status"] in ("verified", "staged"):
        reply["verified_tools"] = sum(r["tools"] for r in stage["verification"]["services"].values())
        if compact:
            reply["tool_names"] = {name: profiles.COMPACT[name] for name in reply["servers"]}
            if "nxak2_background" in reply["tool_names"] and "*" not in reply["box_runtime"]["supported_shapes"]:
                reply["tool_names"]["nxak2_background"] = profiles.COMPACT["nxak2_background"][:3]
    return reply


def _menu(compact=False, custom=False):
    """The Windows menu is interactive. The Agent CLI always returns JSON."""
    import bootstrap
    try:
        _, python = bootstrap.location()
        if not python.is_file():
            print("Install the V2 environment first (option 2).")
            return 2
        report = setup(diagnose=True)
        rows = report["installations"]
        if report["status"] == "ambiguous":
            for i, row in enumerate(rows, 1):
                print(i, row.get("build") or "unknown", row["root"])
            choice = input("Select NX number or press Enter to cancel: ").strip()
            if not choice:
                return 0
            if choice not in {str(i) for i in range(1, len(rows) + 1)}:
                print("Invalid selection.")
                return 2
            root = rows[int(choice) - 1]["root"]
        elif report["status"] == "diagnosed":
            root = report["selected_root"]
        else:
            print("No usable UG installation detected. Use option 6 for offline preview.")
            return 2
        packs = []
        without = []
        if custom:
            print("Optional packs:", " ".join(profiles.PACKS))
            print("Use spaces between names. Enter keeps the standard selection.")
            packs = input("Add packs: ").split()
            print("Optional standard services: draft773 preflight773 guide drawing")
            without = input("Omit services: ").split()
            if set(packs) - set(profiles.PACKS) or set(without) - set(profiles.EXTENSIONS):
                print("Unknown pack or service. No profile created.")
                return 2
        flags = [arg for key in packs for arg in ("--with-pack", key)]
        flags.extend(arg for key in without for arg in ("--without", key))
        if python != Path(sys.executable):
            bootstrap.run([python, "-I", "-B", HERE / "auto_setup69.py",
                           "--compact" if compact else "--standard", "--root", root, *flags])
            return 0
        result = setup(root=Path(root), compact=compact, standard=not compact,
                       packs=packs, without=without)
        verification = result.get("verification", {})
        for name, info in verification.get("services", {}).items():
            print("MCP:", name, info.get("status"), info.get("tools", 0), info.get("check", ""))
        if verification.get("duplicates"):
            print("Duplicate tools:", verification["duplicates"])
        if result["status"] not in ("staged", "verified"):
            print("Profile not ready:", result["status"], result["next_action"])
            return 2
        print("Selected UG:", result["build"], result["selected_root"])
        if "box_runtime" in result:
            runtime = result["box_runtime"]
            print("NX embedded Python:", runtime["embedded_python"] or runtime["python_state"])
            print("Box channel (static check only):", runtime["channel"], runtime["reason"])
            print("Routing evidence:", runtime["routing_state"], "native binaries:", runtime["architecture_state"])
            if runtime["routing_state"] != "static_candidate":
                print("Review before modeling:", runtime["next_action"])
            print("Python candidates:", ", ".join(runtime["python_shapes"]) or "none")
            if runtime.get("unavailable_journals"):
                print("Restore Journals from the verified package:", ", ".join(runtime["unavailable_journals"]))
            print("C# candidates:", ", ".join(runtime["csharp_shapes"]) or "none")
            if "*" not in runtime["supported_shapes"]:
                print("Limited background shapes:", ", ".join(runtime["supported_shapes"]) or "none")
        print("Listed MCP tools:", result["verified_tools"])
        if not compact:
            print("Optional modeling skill:", HERE / "skills" / "nxak-modeling" / "SKILL.md")
            if result["candidate_written"]:
                print("Initial capability report:", Path(result["profile"]).with_name("nxak-capabilities.json"))
        print("Profile:", result["profile"])
        if "jobs_home" in result:
            print("Job home:", result["jobs_home"], "(keep this folder for existing tasks)")
        print("Client import, Journal connection and modeling are NOT verified.")
        if "nxak2_background" not in result["servers"]:
            print("Background disabled. Check runner, build and NXOpen bindings with --diagnose.")
        print("Review and import only the desired entries. Your client settings are unchanged.")
        return 0
    except FAILURES:
        print("Check the V2 environment, installation and profile directory.")
        return 2


def main(argv=None):
    cli = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    select = cli.add_mutually_exclusive_group()
    select.add_argument("--root", type=Path)
    select.add_argument("--version")
    mode = cli.add_mutually_exclusive_group()
    mode.add_argument("--diagnose", action="store_true", help="read-only component scan; no write test")
    mode.add_argument("--prepare-readonly", action="store_true", help="prepare a Journal without loading")
    mode.add_argument("--check", type=Path, help="candidate directory")
    mode.add_argument("--repair", type=Path, help="inspect old candidate and stage in a new directory")
    modes = cli.add_mutually_exclusive_group()
    modes.add_argument("--standard", action="store_true", help="verify the standard modeling extension pack")
    cli.add_argument("--with-pack", dest="packs", choices=profiles.PACKS, action="append", default=[],
                     help="add selected first-party modeling services, repeat as needed")
    cli.add_argument("--without", choices=profiles.EXTENSIONS, action="append", default=[],
                     help="omit an optional standard service, repeat as needed")
    modes.add_argument("--compact", action="store_true", help="restrict generated MCP menus to common checks and background tasks")
    cli.add_argument("--pid", type=int)
    cli.add_argument("--store", type=Path, help="explicit ASCII bridge cache; no fallback")
    cli.add_argument("--out", type=Path, help="new profile directory")
    modes.add_argument("--base", action="store_true", help="legacy unfiltered base services only")
    cli.add_argument("--client-json", type=Path, help="compare an existing MCP JSON without executing it")
    args = cli.parse_args(argv)
    client = args.client_json
    del args.client_json
    if not args.compact and not args.base:
        args.standard = True
    del args.base
    try:
        result = setup(**vars(args))
        if client and result["status"] in ("staged", "verified"):
            checked = Path(result["profile"])
            expected = json.loads(profiles.recovery.read(checked))
            result["client_audit"] = profiles.doctor.audit(client, expected)
            if result["client_audit"]["status"] == "drift":
                result["client_audit"]["action"] = "备份后对照本次生成的 profile 合并服务，并新建会话复查。"
            result["client_calls_verified"] = False
            if result["client_audit"]["status"] != "match":
                result["next_action"] = "check_client_entries_and_restart_before_use"
    except FileExistsError:
        result = dict(FLAGS, status="output_exists", next_action="choose_new_directory")
    except FAILURES:
        result = dict(FLAGS, status="invalid", next_action="check_options_local_paths_and_inventory")
    print(json.dumps(result, allow_nan=False))
    if result.get("client_audit", {}).get("status", "match") != "match":
        return 2
    return 0 if result["status"] in ("staged", "verified", "diagnosed", "prepared") else 2


if __name__ == "__main__":
    if sys.argv[1:] in (["--menu"], ["--menu", "--compact"], ["--menu", "--custom"]):
        sys.exit(_menu(compact="--compact" in sys.argv, custom="--custom" in sys.argv))
    sys.exit(main())
