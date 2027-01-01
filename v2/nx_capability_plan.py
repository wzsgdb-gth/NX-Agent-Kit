"""Read-only capability routing for a local Agent. Never starts NX or writes a profile."""
import argparse
import json
import os
from pathlib import Path
import re
import sys

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parent))

import adapt
import dc_mcp
import nx_process
import runtime774


CAPABILITIES = ("background", "readonly", "preview", "api", "official-mcp")
VERSION = re.compile(r"[0-9]{1,5}(?:\.[0-9]{1,6}){0,3}")
FAILURES = (OSError, ValueError, RuntimeError)


def _build(path):
    return dc_mcp._build(dc_mcp._local(path, directory=False))


def _background(root, build):
    try:
        runner = nx_process.runner(root)
        if _build(runner) != build:
            return "runner_build_mismatch"
    except FAILURES:
        return "check_run_journal"
    directory = runner.parent
    dlls = [p for p in directory.glob("python*.dll") if re.fullmatch(r"python\d{2,3}\.dll", p.name, re.I)]
    if len(dlls) != 1:
        return "check_bundled_python"
    dc_mcp._local(dlls[0], directory=False)
    modules = [p / "NXOpen.pyd" for p in (directory, directory / "python")
               if os.path.lexists(p / "NXOpen.pyd")]
    if len(modules) != 1:
        return "check_python_nxopen"
    if _build(modules[0]) != build:
        return "nxopen_build_mismatch"
    return None


def _bridge(root, exe, build, preview):
    # The C# binding libraries typically carry the release (2612.0),
    # while the UF assembly and ugraf carry the exact maintenance build.
    import preview_build
    system = os.environ.get("SystemRoot")
    if not system or not (Path(system) / "Microsoft.NET/Framework64/v4.0.30319/csc.exe").is_file():
        return "check_framework64_compiler"
    try:
        refs = preview_build.bridge_probe.managed(root, executable=exe, require_uf=preview)
        for ref in refs:
            version = _build(ref)
            if not version or version.split(".")[0] != build.split(".")[0]:
                return "managed_release_mismatch"
        if preview and _build(refs[0].with_name("NXOpen.UF.dll")) != build:
            return "uf_build_mismatch"
    except FAILURES:
        return "check_managed_nxopen"
    return None


def _missing(name, root, exe, build):
    if name == "background":
        return _background(root, build)
    if name in ("readonly", "preview"):
        return _bridge(root, exe, build, name == "preview")
    if name == "api":
        return None if next(adapt.documents(root), None) else "check_nxopen_xml_or_hxx"
    if name == "official-mcp":
        info = dc_mcp.describe(root)
        if not info["available"]:
            return "official_" + info["reason"]
        if info["build"] != build:
            return "official_build_changed"
        return None
    raise ValueError("unknown requirement")


def _candidate(root, required):
    row = dict(root=str(root), build=None, missing={})
    try:
        if adapt._local_path(root) != root:
            raise ValueError()
        dc_mcp._local(root)
        exe = next((p for p in (root / "NXBIN/ugraf.exe", root / "UGII/ugraf.exe")
                    if os.path.lexists(p)), None)
        build = _build(exe) if exe else None
        if not build or not VERSION.fullmatch(build) or int(build.split(".")[0]) == 0:
            raise ValueError()
        row.update(build=build, installation_id=adapt.identifier(root))
        for name in required:
            try:
                reason = _missing(name, root, exe, build)
            except FAILURES:
                reason = "check_local_files"
            if reason:
                row["missing"][name] = reason
        if _build(exe) != build:
            row["missing"]["installation"] = "rescan_changed_build"
    except FAILURES:
        row["missing"]["installation"] = "check_local_root_and_ugraf_version"
    return row


def _next(name, root):
    if name == "official-mcp":
        return ["dc_mcp.py", "--root", root, "--describe"]
    if name == "api":
        return ["adapt.py", "--root", root]
    return ["adapt_local.py", name, "--root", root]


def _profile_route(row):
    # The general dispatch planner still requires the Python runner. Only a
    # dedicated MCP profile can advertise the reduced managed/legacy menu.
    if "installation" in row["missing"]:
        return
    report = runtime774.select(Path(row["root"]))
    row["box_runtime"] = report
    if report["runner_build"] != row["build"]:
        row["missing"].setdefault("background", "runner_build_mismatch")
    elif report["channel"] is None:
        row["missing"]["background"] = report["reason"]
    elif report["channel"] == "csharp" or (
            report["channel"] == "python" and report["python_state"] == "detected"
            and report["python_module_state"] == "present"):
        row["missing"].pop("background", None)


def plan(required, *, version=None, root=None, for_profile=False):
    if not isinstance(required, (list, tuple)) or not required or any(n not in CAPABILITIES for n in required):
        raise ValueError("specify one or more supported capabilities")
    if version is not None and (root is not None or not isinstance(version, str) or not VERSION.fullmatch(version)):
        raise ValueError("specify a numeric version or an explicit root")
    required = list(dict.fromkeys(required))
    paths = [Path(root)] if root is not None else adapt.discover()
    rows = [_candidate(path, required) for path in paths]
    if for_profile and "background" in required:
        for row in rows:
            _profile_route(row)
    matches, alternatives = [], []
    for row in rows:
        build = row["build"]
        row["version_match"] = version is None or bool(build and (build == version or build.startswith(version + ".")))
        if not row["missing"]:
            (matches if row["version_match"] else alternatives).append(row["root"])
    result = dict(protocol="nxak.capability-plan/1", required=required, version=version, candidates=rows,
                  nx_started=False, license_checked=False, execution_authorized=False, session_checked=False,
                  selected_root=None, next_argv=[], alternate_roots=alternatives)
    if len(matches) == 1:
        return dict(result, status="selected", selected_root=matches[0], next_action="verify_selected_inputs",
                    next_argv=[_next(n, matches[0]) for n in required])
    if matches:
        return dict(result, status="ambiguous", next_action="specify_exact_root")
    if alternatives:
        return dict(result, status="unavailable", next_action="review_alternatives_then_specify_root")
    return dict(result, status="unavailable", next_action="inspect_missing_inputs" if rows else "supply_local_root")


def main():
    cli = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    cli.add_argument("--require", choices=CAPABILITIES, action="append", required=True)
    select = cli.add_mutually_exclusive_group()
    select.add_argument("--version")
    select.add_argument("--root", type=Path)
    args = cli.parse_args()
    try:
        report = plan(args.require, version=args.version, root=args.root)
    except FAILURES:
        report = dict(status="invalid", next_action="check_version_and_local_inventory", execution_authorized=False)
    print(json.dumps(report, allow_nan=False))
    return 0 if report["status"] == "selected" else 2


if __name__ == "__main__":
    sys.exit(main())
