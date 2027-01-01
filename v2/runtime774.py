"""Static host-side Journal routing. A filename is evidence, never a successful run."""
import argparse
import json
from pathlib import Path
import re
import sys

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parent))

import dc_mcp
import nx_process


# Exclude the stable-ABI python3.dll, debug builds and extension modules.
_DLL = re.compile(r"python([1-9])(0|[1-9][0-9]?)\.dll", re.ASCII | re.I)
_MANAGED = ("NXOpen.dll", "NXOpen.UF.dll", "NXOpen.Utilities.dll")
_BASIC = ("box", "sphere", "cylinder", "cone")
_COMPOSITE = _BASIC + ("tube", "flange", "shaft", "plate")
CSHARP_SHAPES = _COMPOSITE + ("extrude", "array_plate", "revolve")
_PY36 = CSHARP_SHAPES + ("arc_extrude",)
_ERRORS = (OSError, RuntimeError, ValueError)


def _managed(root, directory, runner_build):
    # Use one complete set. The UF assembly follows the maintenance build,
    # while NXOpen.dll and Utilities may have just the product release.
    missing = "missing"
    for folder in dict.fromkeys((directory / "managed", root / "UGII" / "managed")):
        try:
            dc_mcp._local(folder)
            missing = "incomplete"
            refs = [dc_mcp._local(folder / name, directory=False) for name in _MANAGED]
            versions = [dc_mcp._build(ref) for ref in refs]
            if runner_build and (versions[1] != runner_build or any(
                    not build or build.split(".")[0] != runner_build.split(".")[0]
                    for build in versions)):
                return dict(managed_state="build_mismatch")
            return dict(managed_state="present", managed_layout=folder.relative_to(root).as_posix(),
                        csharp_candidate=True, csharp_shapes=list(CSHARP_SHAPES))
        except FileNotFoundError:
            continue
        except _ERRORS:
            return dict(managed_state="unsafe_or_unreadable")
    return dict(managed_state=missing)


def _python(root, directory, report):
    # NX can install the same versioned DLL both beside run_journal and in
    # its python subdirectory. A different interpreter in either location is ambiguous.
    versions, builds, modules = set(), set(), []
    for folder in (directory, directory / "python"):
        try:
            dc_mcp._local(folder)
        except FileNotFoundError:
            if folder == directory:
                raise
            continue
        for entry in folder.iterdir():
            if entry.name.lower() == "nxopen.pyd":
                modules.append(dc_mcp._local(entry, directory=False))
                continue
            match = _DLL.fullmatch(entry.name)
            if not match:
                continue
            dc_mcp._local(entry, directory=False)
            version = ".".join(match.groups())
            versions.add(version)
            build = dc_mcp._build(entry)
            if build:
                builds.add(build)
                # Only interpret version resources in CPython's own version format.
                major, minor, *_ = build.split(".")
                if major in ("2", "3"):
                    versions.add(major + "." + minor)
            report["python_evidence"].append(entry.relative_to(root).as_posix())
    report["python_evidence"].sort()
    if len(versions) > 1 or len(builds) > 1:
        report["python_state"] = "ambiguous"
    elif versions:
        report.update(embedded_python=versions.pop(), python_state="detected")
    if len(modules) > 1:
        report["python_module_state"] = "ambiguous"
    elif modules:
        build = dc_mcp._build(modules[0])
        mismatch = report["runner_build"] and build != report["runner_build"]
        report.update(python_module=modules[0].relative_to(root).as_posix(),
                      python_module_build=build,
                      python_module_state="build_mismatch" if mismatch else "present")


def detect(root):
    """Static, root-relative evidence only. Never imports NX or starts its runner."""
    report = dict(protocol="nxak.runtime/1", external_python=".".join(map(str, sys.version_info[:3])),
                  embedded_python=None, python_state="unknown", python_evidence=[],
                  python_module=None, python_module_state="missing", python_module_build=None,
                  runner_available=False, runner_layout=None, runner_build=None,
                  managed_layout=None, managed_state="missing", csharp_candidate=False, csharp_shapes=[],
                  execution_verified=False, execution_authorized=False, license_checked=False,
                  nx_started=False, retry_allowed=False)
    if not isinstance(root, (str, Path)):
        return report
    try:
        root = Path(root)
        runner = nx_process.runner(root)
        directory = runner.parent
        report.update(runner_available=True, runner_layout=directory.name, runner_build=dc_mcp._build(runner))
    except _ERRORS:
        return report
    try:
        _python(root, directory, report)
    except _ERRORS:
        return dict(report, python_state="unsafe_or_unreadable", python_module_state="unsafe_or_unreadable")
    if report["python_state"] != "ambiguous" and report["python_module_state"] in ("present", "missing"):
        report.update(_managed(root, directory, report["runner_build"]))
    return report


def select(root, shape="box"):
    """Choose one candidate before submission. The caller must still validate the recipe."""
    report = detect(root)

    python_candidate = False

    def decision(channel, reason, action, *, legacy=False, shapes=()):
        return dict(report, channel=channel, reason=reason, next_action=action,
                    legacy_python=legacy, python_candidate=python_candidate, supported_shapes=list(shapes))

    if not report["runner_available"]:
        return decision(None, "runner_unavailable", "check_local_installation_and_runner")
    if report["python_state"] == "ambiguous":
        return decision(None, "ambiguous_python", "check_matching_nx_python_dll")
    if report["python_state"] == "unsafe_or_unreadable":
        return decision(None, "unreadable_python", "check_local_python_files")
    module = report["python_module_state"]
    if module in ("ambiguous", "build_mismatch"):
        return decision(None, "nxopen_" + module, "check_matching_python_nxopen")
    if report["runner_build"] and (module == "missing" or report["python_state"] == "unknown"):
        # A versioned installation with no Python binding can still run a
        # reviewed managed Journal. No re-submission after launching either one.
        shapes = report["csharp_shapes"]
        if shape in shapes:
            return decision("csharp", "managed_without_python", "verify_managed_journal_and_license",
                            shapes=shapes)
        reason = "missing_python_dll" if report["python_state"] == "unknown" else "missing_python_nxopen"
        return decision(None, reason, "check_python_installation_or_select_managed_shape", shapes=shapes)
    if report["python_state"] == "unknown":
        # Preserve the existing runner contract for layouts without versioned DLLs.
        return decision("python", "python_unverified", "check_embedded_version_before_modeling")

    version = tuple(map(int, report["embedded_python"].split(".")))
    if version[0] == 3 and version >= (3, 7):
        python_candidate = True
        return decision("python", "python_candidate", "verify_nxopen_and_license", shapes=("*",))
    python_shapes = {(3, 5): _BASIC, (3, 6): _PY36}.get(version, ())
    python_candidate = shape in python_shapes
    shapes = tuple(dict.fromkeys((*python_shapes, *report["csharp_shapes"])))
    if shape in report["csharp_shapes"]:
        return decision("csharp", "managed_candidate", "verify_managed_journal_and_license", shapes=shapes)
    if shape in python_shapes:
        return decision("python", "legacy_python_candidate", "verify_legacy_nxopen_and_license",
                        legacy=True, shapes=shapes)
    return decision(None, "unsupported_embedded_python", "review_shape_or_select_compatible_installation",
                    shapes=shapes)


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--shape", default="box")
    result = parser.parse_args()
    report = select(result.root, result.shape)
    print(json.dumps(report, allow_nan=False))
    return 0 if report["channel"] else 2


if __name__ == "__main__":
    sys.exit(main())
