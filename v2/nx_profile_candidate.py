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


def _expected(report, directory, compact=False):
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
    if compact:
        binding["compact"] = True
        for name, server in servers.items():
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


def candidate(required, *, version=None, root=None, out=None, check=None, repair=None, compact=False):
    if (check is None) == (out is None) or (repair is not None and out is None):
        raise ValueError("use --check alone or --out with optional --repair")
    request = dict(version=version, root=root)
    report = route.plan(required, **request)
    report.update(protocol="nxak.profile-candidate/1", client_changed=False, candidate_written=False,
                  nx_actions_executed=False, official_mcp_enabled=False)
    if report["status"] != "selected":
        return report
    directory = _folder(out, new=True) if out is not None else _folder(check)
    source = _folder(repair) if repair is not None else directory
    if repair is not None and source in directory.parents:
        raise ValueError("use a separate output directory")
    config, binding = _expected(report, directory, compact)
    files = _files(config, binding)
    report["build"] = binding["build"]
    report["servers"] = sorted(config["mcpServers"])
    if check is not None or repair is not None:
        original = files if check is not None else _files(*_expected(report, source, compact))
        report["differences"] = _audit(source, original)
        if check is not None and report["differences"]:
            return dict(report, status="drift", next_action="repair_to_new_directory")
    # Only locally generated commands reach the SDK, even if a supplied profile is corrupt.
    verification = asyncio.run(doctor.verify(config))
    report["verification"] = verification
    if not verification["ok"]:
        return dict(report, status="handshake_failed", next_action="check_external_python_and_mcp")
    fresh = route.plan(required, **request)
    if (fresh["selected_root"] != report["selected_root"]
            or files != _files(*_expected(fresh, directory, compact))):
        return dict(report, status="selection_changed", next_action="rescan_before_staging")
    if out is not None:
        _folder(directory, new=True).mkdir(mode=0o700)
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
