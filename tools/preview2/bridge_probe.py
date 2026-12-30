"""NXAK Preview 02. Build a local read-only bridge or check one authorized session."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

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


def detect(root):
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
    rows = [r for r in scan["installations"] if r["root"] == scan["suggested_root"]]
    row = select(rows, processes)
    if not row or scan["running_count"] != len(processes):
        return None, None, scan["next_action"] if not rows else "rescan_session"
    return row, processes[0]["pid"] if processes else None, None


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def inputs(row):
    root = Path(row["root"])
    names = ["NXOpen.dll", "NXOpen.Utilities.dll"]
    choices = [root / bin_name / "managed" for bin_name in ("NXBIN", "UGII")]
    complete = [p for p in choices if all((p / n).is_file() for n in names)]
    if len(complete) != 1:
        raise ValueError("check_managed_references")
    csc = Path(os.environ["SystemRoot"]) / "Microsoft.NET/Framework64/v4.0.30319/csc.exe"
    if not csc.is_file():
        raise ValueError("compiler_unavailable")
    src = BASE / "v2/resident"
    return [Path(row["executable"]), csc, *(complete[0] / n for n in names),
            src / "Bridge.cs", src / "NxPlugin.cs"]


def snapshot(files):
    data = {str(p): digest(p) for p in files}
    return hashlib.sha256(json.dumps(data, sort_keys=True).encode()).hexdigest()


def build(row, parent):
    files = inputs(row)
    identity = snapshot(files)
    _, compiler, nx, utilities, bridge, entry = files
    parent.mkdir(parents=True, exist_ok=True)
    folder = Path(tempfile.mkdtemp(prefix="ro-" + identity[:8] + "-", dir=parent))
    dll = folder / "NxakReadOnly.dll"
    proc = subprocess.run([str(compiler), "/nologo", "/noconfig", "/platform:x64", "/target:library",
                           "/out:" + str(dll), "/reference:System.dll", "/reference:System.Core.dll",
                           "/reference:System.Windows.Forms.dll", "/reference:" + str(nx),
                           "/reference:" + str(utilities), str(bridge), str(entry)],
                          cwd=folder, capture_output=True, timeout=60)
    if proc.returncode or not dll.is_file():
        (folder / "compile.log").write_bytes(proc.stdout + proc.stderr)
        return {"next_action": "review_compile_error", "log": str(folder / "compile.log")}
    if snapshot(files) != identity:
        raise ValueError("inputs_changed_rebuild")
    record = {"root": row["root"], "version": row["product_version"], "inputs": identity,
              "dll_sha256": digest(dll)}
    (folder / "build.json").write_text(json.dumps(record, indent=2), encoding="utf8")
    return {"next_action": "load_in_matching_nx_and_confirm", "dll": str(dll), **record}


def status(root, pid):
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
    return {"connected": True, "work_part": result["work_part"], "next_action": "read_only_ready"}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=["build", "check", "verify"])
    parser.add_argument("--root", type=Path)
    parser.add_argument("--out", type=Path, default=Path.home() / ".nxak-v2/bridges")
    parser.add_argument("--dll", type=Path)
    args = parser.parse_args()
    row, pid, problem = detect(args.root)
    if problem:
        return {"next_action": problem}
    common = {"root": row["root"], "version": row["product_version"]}
    if args.action == "build":
        return {**common, **build(row, args.out.resolve())}
    if args.action == "verify":
        if not args.dll or args.dll.name != "NxakReadOnly.dll":
            return {**common, "next_action": "specify_candidate_dll"}
        saved = json.loads(args.dll.with_name("build.json").read_text(encoding="utf8"))
        ok = (saved.get("root") == row["root"] and saved.get("version") == row["product_version"]
              and saved.get("inputs") == snapshot(inputs(row)) and saved.get("dll_sha256") == digest(args.dll))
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
