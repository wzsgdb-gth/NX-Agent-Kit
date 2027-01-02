"""Install-specific NX configuration check and optional Python signature trial."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent / "tools/preview2")]
import binding_repair as repair
import compat_inventory
import runner_path
import nx_process



def choose(root):
    rows = compat_inventory.scan([root] if root is not None else [])
    if len(rows) != 1:
        raise ValueError("choose_one_installation")
    row = rows[0]
    if root is not None and Path(row["root"]) != root:
        raise ValueError("installation_mismatch")
    return row


def validate(raw, root):
    report = json.loads(raw, object_pairs_hook=repair.unique)
    if (type(report) is not dict or set(report) != {"installation_id","embedded_python","methods"}
            or report["installation_id"] != repair.identity(root)
            or not re.fullmatch(r"3[.]\d+[.]\d+", report["embedded_python"])
            or type(report["methods"]) is not dict
            or set(report["methods"]) != set(repair.METHODS)):
        raise ValueError("invalid_signature_report")
    for method, item in report["methods"].items():
        if item["status"] == "valid":
            if set(item) != {"status","evidence"} or item["evidence"]["method"] != method:
                raise ValueError("different_method")
            repair.signature(item["evidence"], root)
        elif set(item) != {"status"} or item["status"] not in (
                "missing", "not_callable", "unavailable", "unsupported", "access_failed", "no_signature"):
            raise ValueError("unexpected_signature_status")
    return report


def collect(root):
    exe = runner_path.select(root)
    if not exe.is_file() or exe.resolve(strict=True) != exe:
        raise ValueError("missing_runner")
    with tempfile.TemporaryDirectory(prefix="nxak-signature-") as tmp:
        folder = Path(tmp).resolve()
        for name in ("signature_journal.py", "binding_repair.py"):
            shutil.copyfile(HERE / name, folder / name)
        env = nx_process.environment(root, folder)
        subprocess.run([str(exe), str(folder / "signature_journal.py")], cwd=folder, env=env,
                       stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                       check=True, timeout=120, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        return validate(repair.read(folder / "signatures.json"), root)


def output_folder(path, root):
    if (not path.is_absolute() or path.drive.startswith("\\\\") or path.is_relative_to(root)
            or path.resolve() != path or not path.parent.is_dir() or os.path.lexists(path)):
        raise ValueError("new_local_directory_required")
    path.mkdir(mode=0o700)


def write(path, result):
    raw = json.dumps(result, indent=2, allow_nan=False).encode("utf8")
    with path.open("xb") as stream:
        stream.write(raw)
    if path.read_bytes() != raw:
        raise ValueError("write_failed")


def assert_same(row):
    if choose(Path(row["root"])) != row:
        raise ValueError("installation_changed")


def implementation():
    import importlib.metadata
    files = ["adapt.py", "doctor.py", "manager.py", "manager_check.py", "serve.py",
             "channel.py", "engineering.py", "engineering_tools.py", "catalog.py", "reference776.py", "uf_index776.py", "py_index776.py",
             "local_check.py", "api_diagnostics.py", "recovery.py"]
    hashes = [hashlib.sha256((HERE / name).read_bytes()).hexdigest() for name in files]
    hashes.extend([sys.version, importlib.metadata.version("mcp")])
    return hashlib.sha256(json.dumps(hashes).encode()).hexdigest()


def review(row, folder):
    import adapt
    if (not folder.is_absolute() or folder.drive.startswith("\\\\")
            or folder.resolve(strict=True) != folder):
        raise ValueError("expected_local_setup")
    prior = json.loads(repair.read(folder / "report.json"), object_pairs_hook=repair.unique)
    root = Path(row["root"])
    config = repair.read(folder / "nxak2.local.json")
    reasons = []
    if (prior.get("protocol") != "nxak.local-check/1" or prior.get("action") != "setup"
            or prior.get("status") != "review" or prior.get("write_authorized") is not False
            or prior["manager"]["ok"] is not True):
        raise ValueError("invalid_prior_setup")
    if (prior["fingerprint"] != row["fingerprint"] or prior["version"] != row["version"]
            or prior["installation_id"] != repair.identity(root)):
        reasons.append("installation_changed")
    if prior["implementation"] != implementation():
        reasons.append("service_code_or_python_changed")
    if (hashlib.sha256(config).hexdigest() != prior["config_sha256"]
            or json.loads(config, object_pairs_hook=repair.unique) != adapt.config(root)):
        reasons.append("configuration_changed")
    assert_same(row)
    return dict(status="blocked" if reasons else "matched", reasons=reasons,
                action="review", write_authorized=False, handshake_repeated=False,
                next_action="setup_in_new_directory" if reasons else "review_before_import")


def run(action, row, folder):
    if action == "review":
        return review(row, folder)
    root = Path(row["root"])
    result = dict(protocol="nxak.local-check/1", action=action, version=row["version"],
                  installation_id=repair.identity(root), fingerprint=row["fingerprint"],
                  write_authorized=False, automatic_retry=False)
    if action == "setup":
        import manager_check
        output_folder(folder, root)
        config = folder / "nxak2.local.json"
        result["implementation"] = implementation()
        result["manager"] = manager_check.check(root, config)
        if result["implementation"] != implementation() or result["manager"]["ok"] is not True:
            raise ValueError("setup_changed")
        assert_same(row)
        result.update(status="review", config_sha256=hashlib.sha256(config.read_bytes()).hexdigest())
    elif action == "signatures":
        import binding_trial
        if not row["runner_present"]:
            raise ValueError("missing_runner")
        output_folder(folder, root)
        report = collect(root)
        assert_same(row)
        write(folder / "signatures.json", report)
        result["embedded_python"] = report["embedded_python"]
        methods = report["methods"]
        result["methods"] = {name: info["status"] for name, info in methods.items()}
        trials = {}
        for index, name in enumerate(repair.METHODS):
            if methods[name]["status"] == "valid":
                dest = folder / ("method-" + str(index))
                dest.mkdir()
                trials[name] = binding_trial.trial(root, methods[name]["evidence"], dest)
        assert_same(row)
        result.update(status="review" if trials else "blocked", trials=trials,
                      reason=None if trials else "no_unambiguous_python_signature")
    else:
        raise ValueError("unknown_action")
    write(folder / "report.json", result)
    return result


def main():
    cli = argparse.ArgumentParser(allow_abbrev=False)
    cli.add_argument("action", choices=("scan", "setup", "signatures", "review"))
    cli.add_argument("--root", type=Path)
    cli.add_argument("--out", type=Path)
    cli.add_argument("--allow-journal", action="store_true")
    args = cli.parse_args()
    if (args.action == "scan") != (args.out is None):
        cli.error("setup/signatures need a new --out; review needs the original --out")
    if args.allow_journal != (args.action == "signatures") or (args.allow_journal and not args.root):
        cli.error("only signatures requires --root and --allow-journal")
    try:
        if args.action == "scan":
            result = dict(installations=compat_inventory.scan([args.root] if args.root else []),
                          write_authorized=False)
        else:
            result = run(args.action, choose(args.root), args.out)
        print(json.dumps(result, allow_nan=False))
        return 3 if result.get("status") == "blocked" else 0
    except Exception as exc:
        print(json.dumps(dict(status="error", category=type(exc).__name__, automatic_retry=False)))
        return 2


if __name__ == "__main__":
    sys.exit(main())
