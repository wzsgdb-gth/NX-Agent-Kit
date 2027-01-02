"""Stage a newly verified NXAK profile, or compare/repair an existing isolated candidate."""
import argparse
import asyncio
import hashlib
import json
import os
from pathlib import Path
import sys

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parent))

import adapt
import dc_mcp
import doctor
import nx_capability_plan as route
import recovery


PROFILE = "nxak-profile.json"
RECEIPT = "nxak-binding.json"


def _folder(value, *, new=False):
    p = Path(value)
    if (adapt._local_path(p) != p or not p.name or p.name.endswith((" ", "."))
            or any(c in p.name for c in "\r\n$%:") or p.is_reserved()):
        raise ValueError("expected absolute local path")
    dc_mcp._local(p.parent if new else p)
    if new and os.path.lexists(p):
        raise FileExistsError()
    if any(adapt.installed(parent) for parent in p.parents):
        raise ValueError("outside the NX installation only")
    return p


COMPACT = {
    "nxak2_api": ("dev_environment", "dev_api_index", "dev_api_search"),
    "nxak2_adapt": ("dev_discover_nx", "nx_live_capabilities"),
    "nxak2_runtime": ("nx_status", "nx_part_info"),
    "nxak2_background": ("nx_background_submit", "nx_background_status", "nx_background_result",
                         "nx_background_inspect", "nx_background_compare_holes", "nx_background_select"),
}


EXTENSIONS = ("guide", "draft773", "preflight773", "drawing")


# Only these first-party service roles may be selected. Never pass arbitrary commands.
PACKS = {
    "legacy-drawing": ("legacy_drawing773",),
    "legacy-motion": ("legacy_motion773",),
    "legacy-control": ("legacy_control773",),
    "solids": ("primitive", "rotary", "edit", "copy"),
    "features": ("parameters", "surface"),
    "sketch": ("sketch",),
    "inspect": ("inspect", "geometry"),
}


def local_jobs():
    # Avoid passing a non-ASCII working directory to older NX journal runners.
    if str(Path.home()).isascii():
        return None
    return Path(__file__).resolve().parents[1] / ".local"


def _prepare_jobs(path, *, create):
    from resident import candidates
    if not str(path).isascii() or path != local_jobs():
        raise ValueError("install V2 in a writable local ASCII folder")
    candidates._local(path.parent)
    if create and not os.path.lexists(path):
        path.mkdir(mode=0o700)
    candidates._local(path)
    for child in (path / ".nxak-v2", path / ".nxak-v2" / "jobs"):
        if os.path.lexists(child):
            candidates._local(child)


def _expected(report, directory, compact=False, *, standard=False, without=(), packs=()):
    if packs and (not standard or set(packs) - set(PACKS)):
        raise ValueError("invalid modeling pack")
    if (standard and compact) or (without and not standard) or set(without) - set(EXTENSIONS):
        raise ValueError("invalid extension selection")
    root = Path(report["selected_root"])
    row, = [r for r in report["candidates"] if r["root"] == str(root)]
    requirements = sorted(report["required"])
    config = adapt.config(root, background="background" in requirements)
    servers = config["mcpServers"]
    if "api" in requirements and "nxak2_api" not in servers:
        raise ValueError("documentation changed")
    if "nxak2_api" in servers:
        args = servers["nxak2_api"]["args"]
        args[args.index("--db") + 1] = str(directory / "nxak-docs.sqlite")
    binding = dict(schema="nxak.profile/1", root=str(root), build=row["build"],
                   installation_id=row["installation_id"], requirements=requirements)
    if (standard or compact) and "nxak2_background" in servers and local_jobs() is not None:
        binding["jobs_home"] = str(local_jobs())
        servers["nxak2_background"]["args"].extend(["--jobs-home", binding["jobs_home"]])
    if standard:
        enabled = [key for key in EXTENSIONS if key not in without]
        binding.update(mode="standard", extensions=enabled, packs=sorted(set(packs)))
        here = Path(__file__).resolve().parent
        for role in enabled:
            args = (["-I", "-B", str(here / "drawing_mcp771.py")] if role == "drawing"
                    else [str(here / "serve.py"), role])
            if role == "guide":
                args.extend(["--root", str(root)])
            servers["nxak2_" + role] = dict(command=sys.executable, args=args)
        for pack in binding["packs"]:
            for role in PACKS[pack]:
                servers["nxak2_" + role] = dict(command=sys.executable,
                    args=[str(here / "serve.py"), role, "--root", str(root)])
    runtime = row.get("box_runtime", {})
    limited = ("nxak2_background" in servers and runtime.get("supported_shapes")
               and "*" not in runtime["supported_shapes"])
    if limited:
        binding["background_shapes"] = runtime["supported_shapes"]
        binding["background_channels"] = runtime["csharp_shapes"]
        # The four inspection/preview operations still run Python Journals.
        for tool in COMPACT["nxak2_background"][:3]:
            servers["nxak2_background"]["args"].extend(["--only", tool])
    if compact:
        binding["compact"] = True
        for name, server in servers.items():
            if limited and name == "nxak2_background":
                continue
            for tool in COMPACT[name]:
                server["args"].extend(["--only", tool])
    if "official-mcp" in requirements:
        info = dc_mcp.describe(root)
        if not info["available"] or info["build"] != row["build"]:
            raise ValueError("official package changed")
        binding["official_id"] = info["server_id"]
    return config, binding


def _files(config, binding):
    def encode(obj):
        return (json.dumps(obj, sort_keys=True, indent=2) + "\n").encode("ascii")

    profile = encode(config)
    receipt = encode(dict(binding, profile_sha256=hashlib.sha256(profile).hexdigest()))
    return {PROFILE: profile, RECEIPT: receipt}


def _audit(directory, files):
    differences = {}
    for name, data in files.items():
        try:
            path = dc_mcp._local(directory / name, directory=False)
            if recovery.read(path) != data:
                differences[name] = "changed"
        except FileNotFoundError:
            differences[name] = "missing"
        except route.FAILURES:
            differences[name] = "unreadable_or_unsafe"
    return differences


def candidate(required, *, version=None, root=None, out=None, check=None, repair=None, compact=False,
              standard=False, without=(), packs=()):
    if (check is None) == (out is None) or (repair is not None and out is None):
        raise ValueError("use --check alone or --out with optional --repair")
    request = dict(version=version, root=root, for_profile=True)
    report = route.plan(required, **request)
    report.update(protocol="nxak.profile-candidate/1", client_changed=False, candidate_written=False,
                  nx_actions_executed=False, official_mcp_enabled=False)
    if report["status"] != "selected":
        return report
    directory = _folder(out, new=True) if out is not None else _folder(check)
    source = _folder(repair) if repair is not None else directory
    if repair is not None and source in directory.parents:
        raise ValueError("use a separate output directory")
    options = dict(compact=compact, standard=standard, without=without, packs=packs)
    config, binding = _expected(report, directory, **options)
    files = _files(config, binding)
    report["build"] = binding["build"]
    report["servers"] = sorted(config["mcpServers"])
    if check is not None or repair is not None:
        original = files if check is not None else _files(*_expected(report, source, **options))
        report["differences"] = _audit(source, original)
        if check is not None and report["differences"]:
            return dict(report, status="drift", next_action="repair_to_new_directory")
    if "jobs_home" in binding:
        try:
            _prepare_jobs(Path(binding["jobs_home"]), create=out is not None)
        except (ValueError, OSError):
            return dict(report, status="jobs_home_unavailable",
                        next_action="check_local_ascii_install_and_job_directory")
        report["jobs_home"] = binding["jobs_home"]
    # Only locally generated commands reach the SDK, even if a supplied profile is corrupt.
    if standard:
        from service_probe773 import probe
        verification = asyncio.run(probe(config))
    else:
        verification = asyncio.run(doctor.verify(config))
    report["verification"] = verification
    if not verification["ok"]:
        return dict(report, status="handshake_failed", next_action="check_external_python_and_mcp")
    def selected_runtime(plan):
        return next(row.get("box_runtime") for row in plan["candidates"] if row["root"] == plan["selected_root"])

    fresh = route.plan(required, **request)
    if (fresh["selected_root"] != report["selected_root"]
            or selected_runtime(fresh) != selected_runtime(report)
            or files != _files(*_expected(fresh, directory, **options))):
        return dict(report, status="selection_changed", next_action="rescan_before_staging")
    if out is not None:
        _folder(directory, new=True).mkdir(mode=0o700)
        if standard:
            # This point-in-time report is informational. Never import its contents.
            snapshot = dict(verification, build=binding["build"], client_import_verified=False,
                            box_runtime=selected_runtime(report),
                            profile_sha256=hashlib.sha256(files[PROFILE]).hexdigest())
            with (dc_mcp._local(directory) / "nxak-capabilities.json").open("x", encoding="utf8") as f:
                json.dump(snapshot, f, indent=2, sort_keys=True)
        for name, data in files.items():
            with (dc_mcp._local(directory) / name).open("xb") as stream:
                stream.write(data)
    if _audit(directory, files):
        return dict(report, status="readback_failed", next_action="discard_incomplete_candidate")
    return dict(report, status="verified" if check is not None else "staged",
                candidate_written=out is not None, profile=str(directory / PROFILE),
                next_action="review_candidate_before_client_use")


def main():
    cli = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    cli.add_argument("--compact", action="store_true", help="verify and stage reduced menus")
    cli.add_argument("--require", choices=route.CAPABILITIES, action="append", required=True)
    select = cli.add_mutually_exclusive_group()
    select.add_argument("--version")
    select.add_argument("--root", type=Path)
    action = cli.add_mutually_exclusive_group(required=True)
    action.add_argument("--out", type=Path, help="new absolute local candidate directory")
    action.add_argument("--check", type=Path, help="recheck a previously staged candidate directory")
    cli.add_argument("--repair", type=Path, help="compare old candidate and rebuild under --out")
    args = cli.parse_args()
    if args.repair and not args.out:
        cli.error("--repair requires --out")
    try:
        result = candidate(args.require, version=args.version, root=args.root, out=args.out,
                           check=args.check, repair=args.repair, compact=args.compact)
    except FileExistsError:
        result = dict(status="output_exists", next_action="choose_new_directory")
    except route.FAILURES:
        result = dict(status="invalid", next_action="check_local_paths_and_inventory")
    print(json.dumps(result, allow_nan=False))
    return 0 if result["status"] in ("staged", "verified") else 2


if __name__ == "__main__":
    sys.exit(main())
