"""NXAK Preview 02. Build a local read-only bridge or check one authorized session."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import uuid

HERE = Path(__file__).resolve().parent
BASE = HERE if (HERE / "v2").is_dir() else HERE.parents[1]
sys.path.insert(0, str(BASE / "v2"))
from resident import session


def select(rows, processes):
    if len(rows) != 1 or len(processes) > 1:
        return None
    if processes and os.path.normcase(processes[0]["path"]) != os.path.normcase(rows[0]["executable"]):
        return None
    return rows[0]


def detect(root, *, separate=False):
    scan = BASE / "tools/preview1_1/Discover-NX.ps1"
    ps = Path(os.environ["SystemRoot"]) / "System32/WindowsPowerShell/v1.0/powershell.exe"
    code = """
$ErrorActionPreference='Stop'
[Console]::OutputEncoding=[Text.UTF8Encoding]::new($false)
$params=@{}
if ($env:NXAK_SCAN_ROOT) { $params.Root=$env:NXAK_SCAN_ROOT }
$d=& $env:NXAK_SCAN_PATH @params -Json | ConvertFrom-Json
$p=@(Get-Process -Name ugraf -ErrorAction SilentlyContinue | ForEach-Object {
  @{pid=$_.Id;path=[string]$_.Path}
})
@{scan=$d;processes=$p} | ConvertTo-Json -Compress -Depth 8
"""
    run = subprocess.run([str(ps), "-NoProfile", "-NonInteractive", "-Command", code],
                         env=dict(os.environ, NXAK_SCAN_ROOT=str(root or ""), NXAK_SCAN_PATH=str(scan)),
                         capture_output=True, timeout=25, check=True)
    data = json.loads(run.stdout.decode("utf-8-sig"))
    scan, processes = data["scan"], data["processes"]
    if separate and root and len(scan["installations"]) == 1:
        explicit = scan["installations"][0]
        if (Path(explicit["root"]) == Path(root).absolute()
                and (scan["suggested_root"] != explicit["root"]
                     or scan["running_count"] != len(processes)
                     or not select([explicit], processes))):
            return explicit, None, "select_session" if len(processes) > 1 else "resolve_session_mismatch"
    rows = [r for r in scan["installations"] if r["root"] == scan["suggested_root"]]
    row = select(rows, processes)
    if not row or scan["running_count"] != len(processes):
        return None, None, scan["next_action"] if not rows else "rescan_session"
    return row, processes[0]["pid"] if processes else None, None


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def managed(root, *, executable=None, require_uf=False):
    """Use one complete reference set, preferring the selected executable's layout."""
    names = ("NXOpen.dll", "NXOpen.Utilities.dll", "NXOpen.UF.dll")
    required = names if require_uf else names[:2]
    choices = [root / sub / "managed" for sub in ("NXBIN", "UGII")]
    if executable is not None:
        if not isinstance(executable, (str, Path)):
            raise ValueError("check_managed_references")
        exe = Path(executable)
        if (not exe.is_absolute() or ".." in exe.parts
                or exe not in [folder.parent / "ugraf.exe" for folder in choices]
                or not exe.is_file() or exe.resolve(strict=True) != exe):
            raise ValueError("check_managed_references")
        local = exe.parent / "managed"
        # Even a single local assembly indicates this layout is in use. Do not
        # silently switch to another set if this installation is incomplete.
        if any(os.path.lexists(local / name) for name in names):
            choices = [local]
    complete = [folder for folder in choices if all((folder / name).is_file() for name in required)]
    if len(complete) != 1:
        raise ValueError("check_managed_references")
    folder = complete[0]
    if any((folder / name).resolve(strict=True) != folder / name for name in required):
        raise ValueError("check_managed_references")
    return [folder / name for name in names[:2]]


def inputs(row, *, measure=False, stamped=False):
    if stamped and measure:
        raise ValueError("stamp_requires_read_only")
    refs = managed(Path(row["root"]), executable=row["executable"], require_uf=measure)
    csc = Path(os.environ["SystemRoot"]) / "Microsoft.NET/Framework64/v4.0.30319/csc.exe"
    if not csc.is_file():
        raise ValueError("compiler_unavailable")
    src = BASE / "v2/resident"
    if measure:
        uf = refs[0].with_name("NXOpen.UF.dll")
        if not uf.is_file() or uf.resolve() != uf.absolute():
            raise ValueError("check_managed_references")
        refs.append(uf)
    return [Path(row["executable"]), csc, *refs,
            src / "Bridge.cs", src / "NxPlugin.cs"]


def snapshot(files):
    data = {str(p): digest(p) for p in files}
    return hashlib.sha256(json.dumps(data, sort_keys=True).encode()).hexdigest()


def build(row, parent, *, measure=False, stamped=False):
    files = inputs(row, measure=measure, stamped=stamped)
    identity = snapshot(files)
    _, compiler, nx, utilities, *optional, bridge, entry = files
    flags = ["/define:NXAK_MEASURE", "/reference:" + str(optional[0])] if measure else []
    parent.mkdir(parents=True, exist_ok=True)
    folder = Path(tempfile.mkdtemp(prefix="ro-" + identity[:8] + "-", dir=parent))
    dll = folder / ("NxakMeasure.dll" if measure else "NxakReadOnly.dll")
    if stamped:
        build_id = uuid.uuid4().hex
        dll = folder / ("NxakReadOnly_" + build_id + ".dll")
        stamp = folder / "BuildStamp.cs"
        source = ('internal static class NxakBuildStamp { internal const string Id = "'
                  + build_id + '"; }').encode("ascii")
        with stamp.open("xb") as stream:
            stream.write(source)
        layout = "NXAK_UGII" if files[0].parent.name.upper() == "UGII" else "NXAK_NXBIN"
        flags.extend(["/define:NXAK_STAMP", "/define:" + layout, str(stamp)])
    proc = subprocess.run([str(compiler), "/nologo", "/noconfig", "/platform:x64", "/target:library",
                           "/out:" + str(dll), "/reference:System.dll", "/reference:System.Core.dll",
                           "/reference:System.Windows.Forms.dll", "/reference:" + str(nx),
                           "/reference:" + str(utilities), *flags, str(bridge), str(entry)],
                          cwd=folder, capture_output=True, timeout=60)
    if proc.returncode or not dll.is_file():
        (folder / "compile.log").write_bytes(proc.stdout + proc.stderr)
        return {"next_action": "review_compile_error", "log": str(folder / "compile.log")}
    if snapshot(files) != identity or (stamped and stamp.read_bytes() != source):
        raise ValueError("inputs_changed_rebuild")
    record = {"measure": measure, "root": row["root"], "version": row["product_version"], "inputs": identity,
              "dll_sha256": digest(dll)}
    if stamped:
        record["build_id"] = build_id
    (folder / "build.json").write_text(json.dumps(record, indent=2), encoding="utf8")
    return {"next_action": "load_in_matching_nx_and_confirm", "dll": str(dll), **record}


def status(root, pid, detail=False, *, measure=False):
    if not pid:
        return {"next_action": "start_matching_nx"}
    found = session.discover(root)
    matches = [r for r in found["candidates"] if r["protocol"] == 2 and r["pid_hint"] == pid]
    if found["partial"] or len(matches) > 1:
        return {"next_action": "resolve_multiple_grants"}
    if not matches:
        return {"next_action": "check_read_only_grant"}
    selected = session.Session(root, matches[0]["profile"])
    result = selected.ask("nx_status").get("result", {})
    if (result.get("connected") is not True or result.get("session_pid") != pid
            or type(result.get("work_part")) is not bool):
        return {"next_action": "check_heartbeat"}
    basic = {"connected": True, "work_part": result["work_part"], "next_action": "read_only_ready"}
    if not detail:
        return basic
    basic.update(units=None, bodies_api="not_checked", units_api="not_checked")
    if not result["work_part"]:
        return {**basic, "next_action": "open_test_part"}
    unit = result.get("units")
    if unit in ("mm", "in"):
        basic.update(units=unit, units_api="verified")
    else:
        basic["next_action"] = "check_units_or_bridge_version"
    tag = result.get("work_part_tag")
    if not isinstance(tag, str) or not tag.isdecimal():
        return {**basic, "next_action": "check_work_part_identity"}
    counts = selected.ask("nx_part_info").get("result", {})
    after = selected.ask("nx_status").get("result", {})
    if (counts.get("work_part_tag", tag) != tag or after.get("connected") is not True or after.get("work_part") is not True
            or after.get("session_pid") != pid or after.get("work_part_tag") != tag
            or after.get("units") != unit):
        return {"connected": False, "next_action": "recheck_session_and_part"}
    count = counts.get("body_count")
    if (counts.get("work_part") is not True or counts.get("connected") is not True
            or type(count) is not int or not 0 <= count <= 10000):
        return {**basic, "bodies_api": "unconfirmed", "next_action": "check_part_info"}
    if "work_part_tag" not in counts:
        return {**basic, "bodies_api": "called_without_identity", "next_action": "update_read_only_bridge"}
    if measure and "measurement" in counts:
        basic["measurement"] = counts["measurement"]
    return {**basic, "bodies_api": "verified", "body_count": count}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=["build", "check", "verify"])
    parser.add_argument("--root", type=Path)
    parser.add_argument("--out", type=Path, default=Path.home() / ".nxak-v2/bridges")
    parser.add_argument("--dll", type=Path)
    parser.add_argument("--measure", action="store_true", help="build optional UF measurement edition")
    args = parser.parse_args()
    if args.measure and args.action != "build":
        parser.error("--measure is for build only")
    row, pid, problem = detect(args.root)
    if problem:
        return {"next_action": problem}
    common = {"root": row["root"], "version": row["product_version"]}
    if args.action == "build":
        return {**common, **build(row, args.out.resolve(), measure=args.measure)}
    if args.action == "verify":
        if not args.dll or args.dll.name not in ("NxakReadOnly.dll", "NxakMeasure.dll"):
            return {**common, "next_action": "specify_candidate_dll"}
        saved = json.loads(args.dll.with_name("build.json").read_text(encoding="utf8"))
        measure = args.dll.name == "NxakMeasure.dll"
        ok = (saved.get("measure", False) is measure and saved.get("root") == row["root"] and saved.get("version") == row["product_version"]
              and saved.get("inputs") == snapshot(inputs(row, measure=measure)) and saved.get("dll_sha256") == digest(args.dll))
        return {**common, "next_action": "candidate_matches" if ok else "rebuild_required"}
    return {**common, **status(Path(row["root"]), pid)}


if __name__ == "__main__":
    try:
        report = main()
    except (OSError, ValueError, TypeError, KeyError, EOFError, AttributeError,
            RecursionError, subprocess.SubprocessError) as exc:
        reason = str(exc) if str(exc) in {"compiler_unavailable", "inputs_changed_rebuild",
                                          "check_managed_references"} else "check_local_environment_or_grant"
        report = {"next_action": reason, "error": type(exc).__name__}
    print(json.dumps({"schema": 1, "write_allowed": False, "connected": False, **report}))
    sys.exit(0 if report["next_action"] in {"read_only_ready", "candidate_matches",
                                           "load_in_matching_nx_and_confirm"} else 2)
