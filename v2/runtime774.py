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
CSHARP_ONLY_STEPS = ("prism", "arc_extrude", "freeform")
# These top-level shapes are rejected by the embedded Journal before 3.7.
PYTHON_ONLY_SHAPES = ("surface_patch", "face_offset", "heal_hole", "surface_thicken", "surface_trim", "surface_sew")
_BASIC = ("box", "sphere", "cylinder", "cone")
_COMPOSITE = _BASIC + ("tube", "flange", "shaft", "plate")
_PROFILES = _COMPOSITE + ("extrude", "array_plate", "revolve")
_PY36 = _PROFILES + ("arc_extrude",)
MANAGED_NATIVE = ("native_hub", "native_shaft", "native_sketch", "native_pattern", "native_nodes", "native_bearing")
CSHARP_SHAPES = (_PROFILES + ("arc_extrude", "vpulley", "keyed_pulley", "compound", "parametric")
                 + MANAGED_NATIVE + ("native_edit",))
_ERRORS = (OSError, RuntimeError, ValueError)


_JOURNALS = {
    "Box774.cs": _PROFILES + ("arc_extrude", "compound", "parametric"),
    "Pulley774.cs": ("vpulley", "keyed_pulley"),
    "Native774.cs": ("native_hub", "native_shaft"),
    "Bearing774.cs": ("native_bearing",),
    "Sketch774.cs": ("native_sketch",),
    "Pattern774.cs": ("native_pattern", "native_nodes"),
}
_BY_SHAPE = {kind: name for name, kinds in _JOURNALS.items() for kind in kinds}


def journal_for(kind):
    """Resolve only a fixed, local, nonempty Journal. Edited copies use their original kind."""
    if kind not in _BY_SHAPE:
        raise ValueError("unsupported C# journal")
    path = Path(__file__).resolve().with_name(_BY_SHAPE[kind])
    try:
        info = path.lstat()
        if (not path.is_symlink() and not getattr(info, "st_file_attributes", 0) & 0x400
                and path.is_file() and info.st_size and info.st_nlink == 1):
            return path
    except OSError:
        pass
    raise ValueError("missing or redirected C# journal")


def _installed():
    unavailable = []
    for name, kinds in _JOURNALS.items():
        try:
            journal_for(kinds[0])
        except ValueError:
            unavailable.append(name)
    active = [k for k in CSHARP_SHAPES if k in _BY_SHAPE and _BY_SHAPE[k] not in unavailable]
    editable = [k for k in MANAGED_NATIVE if k in active]
    if editable and "native_edit" in CSHARP_SHAPES:
        active.append("native_edit")
    return active, editable, unavailable


def _machine(path):
    """Read a bounded native PE header without loading binaries or trusting PATH."""
    # Do not apply this check to managed assemblies. AnyCPU is common there.
    with path.open("rb") as stream:
        header = stream.read(64)
        if len(header) < 64 or header[:2] != b"MZ":
            return None
        offset = int.from_bytes(header[60:], "little")
        if not 64 <= offset <= 1024 * 1024:
            return None
        stream.seek(offset)
        image = stream.read(6)
        if len(image) != 6 or image[:4] != b"PE\x00\x00":
            return None
        code = int.from_bytes(image[4:], "little")
        return {0x14C: "x86", 0x8664: "x64", 0xAA64: "arm64"}.get(code)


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
            active, editable, unavailable = _installed()
            limits = {}
            if "native_edit" in active:
                limits["native_edit"] = dict(kinds=editable, copy_only=True)
            for shape in ("compound", "parametric"):
                if shape in active:
                    limits[shape] = dict(solids=["box", "cylinder", "cone", "sphere"],
                                         modes=["unite", "subtract", "intersect"],
                                         first_profiles=["extrude", "revolve"],
                                         first_only=["extrude", "revolve", "freeform"],
                                         initial_or_boolean_profiles=["prism", "arc_extrude"],
                                         csharp_only_steps=list(CSHARP_ONLY_STEPS),
                                         cuts=["hole", "grid", "circle"],
                                         finishes=["chamfer", "fillet"])
            return dict(managed_state="present", managed_layout=folder.relative_to(root).as_posix(),
                        csharp_candidate=bool(active), csharp_shapes=active, csharp_limits=limits,
                        unavailable_journals=unavailable)
        except FileNotFoundError:
            continue
        except _ERRORS:
            return dict(managed_state="unsafe_or_unreadable")
    return dict(managed_state=missing)


def _python(root, directory, report):
    # NX can install the same versioned DLL both beside run_journal and in
    # its python subdirectory. A different interpreter in either location is ambiguous.
    versions, builds, modules = set(), set(), []
    machines = report["machine_evidence"]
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
                machines[entry.relative_to(root).as_posix()] = _machine(entry)
                continue
            match = _DLL.fullmatch(entry.name)
            if not match:
                continue
            dc_mcp._local(entry, directory=False)
            machines[entry.relative_to(root).as_posix()] = _machine(entry)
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
    report["python_builds"] = sorted(builds)
    report["machine_evidence"] = dict(sorted(machines.items()))
    known = set(machines.values()) - {None}
    if len(known) > 1:
        report["architecture_state"] = "conflict"
    elif len(machines) > 1 and None not in machines.values():
        report["architecture_state"] = "matched"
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
                  managed_layout=None, managed_state="missing", csharp_candidate=False, csharp_shapes=[], unavailable_journals=[],
                  csharp_limits={}, python_builds=[], machine_evidence={}, architecture_state="unverified",
                  execution_verified=False, execution_authorized=False, license_checked=False,
                  nx_started=False, retry_allowed=False)
    if not isinstance(root, (str, Path)):
        return report
    try:
        root = Path(root)
        runner = nx_process.runner(root)
        directory = runner.parent
        report.update(runner_available=True, runner_layout=directory.name, runner_build=dc_mcp._build(runner),
                      machine_evidence={runner.relative_to(root).as_posix(): _machine(runner)})
    except _ERRORS:
        return report
    try:
        _python(root, directory, report)
    except _ERRORS:
        return dict(report, python_state="unsafe_or_unreadable", python_module_state="unsafe_or_unreadable")
    if (report["architecture_state"] != "conflict" and report["python_state"] != "ambiguous"
            and report["python_module_state"] in ("present", "missing")):
        report.update(_managed(root, directory, report["runner_build"]))
    return report


def select(root, shape="box"):
    """Choose one candidate before submission. The caller must still validate the recipe."""
    report = detect(root)

    python_shapes = ()

    def decision(channel, reason, action, *, legacy=False, shapes=()):
        if reason in ("architecture_conflict", "ambiguous_python", "nxopen_ambiguous", "nxopen_build_mismatch"):
            state = "conflict"
        elif not channel:
            state = "conflict" if report["managed_state"] == "build_mismatch" else "blocked"
        elif not report["runner_build"] or not report["machine_evidence"].get(report["runner_layout"] + "/run_journal.exe"):
            state = "unverified"
        elif channel == "python" and (report["architecture_state"] != "matched" or not report["python_builds"]):
            state = "unverified"
        else:
            state = "static_candidate"
        # detect() describes the installation. Both candidate flags here
        # describe the requested shape, as explicit engine selection does.
        return dict(report, channel=channel, reason=reason, next_action=action, routing_state=state,
                    csharp_candidate=bool(channel and shape in report["csharp_shapes"]),
                    legacy_python=legacy, python_candidate=shape in python_shapes or "*" in python_shapes,
                    python_shapes=list(python_shapes), supported_shapes=list(shapes))

    if not report["runner_available"]:
        return decision(None, "runner_unavailable", "check_local_installation_and_runner")
    if report["architecture_state"] == "conflict":
        return decision(None, "architecture_conflict", "check_runner_python_and_nxopen_architecture")
    if report["python_state"] == "ambiguous":
        return decision(None, "ambiguous_python", "check_matching_nx_python_dll")
    if report["python_state"] == "unsafe_or_unreadable":
        return decision(None, "unreadable_python", "check_local_python_files")
    module = report["python_module_state"]
    if module in ("ambiguous", "build_mismatch"):
        return decision(None, "nxopen_" + module, "check_matching_python_nxopen")
    unavailable = _BY_SHAPE.get(shape) in report["unavailable_journals"] or (
        shape == "native_edit" and report["unavailable_journals"] and shape not in report["csharp_shapes"])
    if report["runner_build"] and (module == "missing" or report["python_state"] == "unknown"):
        # A versioned installation with no Python binding can still run a
        # reviewed managed Journal. No re-submission after launching either one.
        shapes = report["csharp_shapes"]
        if shape in shapes:
            return decision("csharp", "managed_without_python", "verify_managed_journal_and_license",
                            shapes=shapes)
        if unavailable:
            return decision(None, "journal_unavailable", "restore_verified_package", shapes=shapes)
        reason = "missing_python_dll" if report["python_state"] == "unknown" else "missing_python_nxopen"
        return decision(None, reason, "check_python_installation_or_select_managed_shape", shapes=shapes)
    if report["python_state"] == "unknown":
        if shape in PYTHON_ONLY_SHAPES:
            # Host Python does not establish the required embedded version.
            return decision(None, "python_version_required", "check_embedded_python_37_or_newer")
        # Preserve the existing runner contract for legacy layouts and recipes.
        return decision("python", "python_unverified", "check_embedded_version_before_modeling")

    version = tuple(map(int, report["embedded_python"].split(".")))
    if version[0] == 3 and version >= (3, 7):
        python_shapes = ("*",)
        return decision("python", "python_candidate", "verify_nxopen_and_license", shapes=("*",))
    python_shapes = {(3, 5): _BASIC, (3, 6): _PY36}.get(version, ())
    shapes = tuple(dict.fromkeys((*python_shapes, *report["csharp_shapes"])))
    if shape in report["csharp_shapes"]:
        return decision("csharp", "managed_candidate", "verify_managed_journal_and_license", shapes=shapes)
    if shape in python_shapes:
        return decision("python", "legacy_python_candidate", "verify_legacy_nxopen_and_license",
                        legacy=True, shapes=shapes)
    if unavailable:
        return decision(None, "journal_unavailable", "restore_verified_package", shapes=shapes)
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
