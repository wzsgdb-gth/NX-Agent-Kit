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
CSHARP_SHAPES = ("box", "sphere", "cylinder", "cone")
_ERRORS = (OSError, RuntimeError, ValueError)


def _managed(root, directory):
    # Do not combine partial sets of references across different layouts.
    for folder in dict.fromkeys((directory / "managed", root / "UGII" / "managed")):
        try:
            dc_mcp._local(folder)
            for name in _MANAGED:
                dc_mcp._local(folder / name, directory=False)
            return True
        except _ERRORS:
            continue
    return False


def detect(root):
    """Inspect only the selected runner's layout. No PATH search, imports of NX, or launches."""
    report = dict(protocol="nxak.runtime/1", external_python=".".join(map(str, sys.version_info[:3])),
                  embedded_python=None, python_state="unknown", python_evidence=[],
                  runner_available=False, runner_layout=None, csharp_candidate=False, csharp_shapes=[],
                  execution_verified=False, execution_authorized=False, license_checked=False,
                  nx_started=False, retry_allowed=False)
    if not isinstance(root, (str, Path)):
        return report
    try:
        root = Path(root)
        directory = nx_process.runner(root).parent
    except _ERRORS:
        return report

    report.update(runner_available=True, runner_layout=directory.name)
    versions = []
    try:
        for entry in directory.iterdir():
            match = _DLL.fullmatch(entry.name)
            if match:
                dc_mcp._local(entry, directory=False)
                versions.append(".".join(match.groups()))
                report["python_evidence"].append(entry.relative_to(root).as_posix())
    except _ERRORS:
        return dict(report, python_state="unsafe_or_unreadable")

    report["python_evidence"].sort()
    if len(versions) == 1:
        report.update(embedded_python=versions[0], python_state="detected")
    elif versions:
        return dict(report, python_state="ambiguous")
    if _managed(root, directory):
        report.update(csharp_candidate=True, csharp_shapes=list(CSHARP_SHAPES))
    return report


def select(root, shape="box"):
    """Choose one candidate before submission. The caller must still validate the recipe."""
    report = detect(root)

    def decision(channel, reason, action, *, legacy=False, shapes=()):
        return dict(report, channel=channel, reason=reason, next_action=action,
                    legacy_python=legacy, supported_shapes=list(shapes))

    if not report["runner_available"]:
        return decision(None, "runner_unavailable", "check_local_installation_and_runner")
    if report["python_state"] == "ambiguous":
        return decision(None, "ambiguous_python", "check_matching_nx_python_dll")
    if report["python_state"] == "unsafe_or_unreadable":
        return decision(None, "unreadable_python", "check_local_python_files")
    if report["python_state"] == "unknown":
        # Preserve the existing runner contract for layouts without versioned DLLs.
        return decision("python", "python_unverified", "check_embedded_version_before_modeling")

    version = tuple(map(int, report["embedded_python"].split(".")))
    if version[0] == 3 and version >= (3, 7):
        return decision("python", "python_candidate", "verify_nxopen_and_license", shapes=("*",))
    python_shapes = _BASIC if version in ((3, 5), (3, 6)) else ()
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
