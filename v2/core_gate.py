"""Offline release gate. Run with an external Python 3.12 environment and a trusted checkout."""
import argparse
import io
import json
import os
from pathlib import Path
import re
import subprocess
import sys
from tempfile import TemporaryDirectory
import zipfile

HERE = Path(__file__).resolve().parent
if __name__ == "__main__":
    sys.path.insert(0, str(HERE))
import core_bundle
import plugin_bundle
import package_v2 as pack
import provenance


def checked_archive(path):
    """Checksums alone do not establish trust. Require this checkout's exact payload."""
    info = pack.verify(path)
    data = pack.regular(path, pack.ARCHIVE_LIMIT)
    if pack.digest(data) != info["sha256"]:
        raise ValueError("package changed")
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        for name in pack.FILES:
            if pack.source_bytes(HERE.parent / name) != archive.read(name):
                raise ValueError("rebuild from current trusted checkout")
    return info, data


def test_summary(log):
    end = re.search(r"Ran (\d+) tests? in [^\n]+\s+OK(?: \(skipped=(\d+)\))?\s*$", log)
    if not end or int(end[1]) <= int(end[2] or 0):
        raise ValueError("missing successful suite result")
    return {"total": int(end[1]), "skipped": int(end[2] or 0)}


def clean_env(home):
    env = {k: v for k, v in os.environ.items() if k.upper() in {
        "SYSTEMROOT", "COMSPEC", "PATH", "PATHEXT", "WINDIR", "TEMP", "TMP",
        "PROGRAMFILES", "PROGRAMFILES(X86)", "PROGRAMDATA", "SYSTEMDRIVE", "LANG",
    }}
    env.update(HOME=str(home), USERPROFILE=str(home), PYTHONNOUSERSITE="1",
               PYTHONDONTWRITEBYTECODE="1", PYTHONUTF8="1")
    return env


def run(code, directory, env, *args, timeout=180):
    boot = "import sys,os;sys.path.insert(0,os.getcwd());" + code
    result = subprocess.run([sys.executable, "-I", "-B", "-X", "utf8", "-c", boot, *args],
                            cwd=directory, env=env, timeout=timeout, capture_output=True,
                            text=True, encoding="utf8", errors="replace")
    if result.returncode:
        failures = re.findall(r"^(?:FAIL|ERROR): ([A-Za-z0-9_]+)", result.stderr, re.M)
        raise RuntimeError("isolated check failed " + ",".join(failures[:8]))
    return result


PROBE = """
import adapt, asyncio, doctor, json
from pathlib import Path
root = Path(sys.argv[1])
for name in ['NXBIN/ugraf.exe','NXBIN/run_journal.exe','NXBIN/Managed/NXOpen.xml']:
    path = root / name
    path.parent.mkdir(parents=True,exist_ok=True)
    path.touch()
print(json.dumps(asyncio.run(doctor.verify(adapt.config(root, background=True)))))
"""


def check(path):
    if sys.version_info[:2] != (3, 12) or sys.prefix == sys.base_prefix:
        raise ValueError("use an independent Python 3.12 virtual environment")
    if Path(sys.prefix).resolve().is_relative_to(HERE.parent):
        raise ValueError("use a virtual environment outside the repository")
    info, data = checked_archive(path)
    with TemporaryDirectory(prefix="nxak-gate-") as tmp:
        work = Path(tmp).resolve()
        code = work / "candidate" / "v2"
        home = work / "home"
        home.mkdir()
        env = clean_env(home)
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            for name in pack.FILES:
                dest = work / "candidate" / name
                dest.parent.mkdir(parents=True, exist_ok=True)
                with dest.open("xb") as stream:
                    stream.write(archive.read(name))
        # Run the smaller edition with no SDK or optional services physically present.
        core = core_bundle.check_sources(code.parent)
        plugins = plugin_bundle.check_sources(code.parent)
        sources = provenance.audit_sources(code.parent)
        if sources["legacy_import_hints"]:
            raise ValueError("unexpected legacy imports")
        run("import runpy;sys.argv=['pip','check'];runpy.run_module('pip',run_name='__main__')",
            code, env)
        contract = json.loads(run(
            "import runpy;runpy.run_path('core_contract.py',run_name='__main__')", code, env
        ).stdout)
        if not contract["ok"] or contract["matched_count"] != contract["v1_count"]:
            raise ValueError("contract coverage")
        probe = json.loads(run(PROBE, code, env, str(work / "mock NX")).stdout)
        if not probe["ok"] or set(probe["services"]) != {"adapt","runtime","api","background"}:
            raise ValueError("MCP startup")
        suite = run("import unittest;unittest.main(module=None,argv=['gate','discover','-s','tests','-v'])",
                    code, env, timeout=600)
        summary = test_summary(suite.stderr)
        skipped = re.findall(r"^(test_\w+) .*? \.\.\. skipped ", suite.stderr, re.M)
        optional = {"test_manager_with_local_stub", "test_bundled_catalog", "test_symbolic_link_note"}
        if (len(skipped) != summary["skipped"] or set(skipped) - optional):
            raise ValueError("unexpected skipped tests")
        summary["skipped_tests"] = skipped
        return {
            "schema": 1, "package_sha256": info["sha256"], "offline_passed": True,
            "production_ready": False, "v1_cutover": False, "nx_actions_executed": False,
            "standalone_plugins": plugins,
            "suite": summary, "handshakes": probe["services"], "standalone_core": core,
            "legacy_import_hints": 0, "source_counts": sources["v2_files"],
            "dynamic_sites_for_review": len(sources["dynamic_and_process_calls"]),
            "contracts": {k: contract[k] for k in (
                "role_count", "tool_count", "v1_count", "matched_count",
                "parameter_change_count", "parameter_changes", "behavior_verified", "v2_only")},
        }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("package", type=Path)
    parser.add_argument("--report", type=Path, required=True)
    args = parser.parse_args()
    try:
        if args.report.exists():
            raise FileExistsError()
        report = check(args.package.resolve(strict=True))
        with args.report.open("x", encoding="utf8") as out:
            json.dump(report, out, indent=2, sort_keys=True)
        print(json.dumps({"offline_passed": True, "suite": report["suite"],
                          "sha256": report["package_sha256"]}))
    except (OSError, ValueError, KeyError, RuntimeError, zipfile.BadZipFile,
            subprocess.SubprocessError) as exc:
        message = str(exc) if type(exc) in (RuntimeError, ValueError) else type(exc).__name__
        parser.exit(2, "Gate failed: " + message[:180] + "\n")


if __name__ == "__main__":
    main()
