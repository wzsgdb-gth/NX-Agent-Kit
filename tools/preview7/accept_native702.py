"""Check a newly generated native hub across two extra isolated NX processes."""
import argparse
import asyncio
import hashlib
import json
import math
from pathlib import Path
import re
import subprocess
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import verify_compound69


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def phases(package, root, home, lab, kind):
    sys.path.insert(0, str(package / "v2"))
    import background
    import nx_process
    record = json.loads((home / (kind + ".json")).read_bytes())
    key = record["task_id"]
    if not re.fullmatch("[0-9a-f]{32}", key) or record["case"] != kind:
        raise ValueError("wrong test fixture")
    source = home / ".nxak-v2" / "jobs" / key / "model.prt"
    if source.resolve(strict=True) != source or digest(source) != record["sha256"]:
        raise ValueError("source changed")
    lab.mkdir(exist_ok=False)
    copy = lab / "copy.prt"
    with copy.open("xb") as stream:
        stream.write(source.read_bytes())
    original = record["sha256"]
    if digest(copy) != original:
        raise ValueError("copy changed")
    exe = background.runner(root)
    binding = background.runner_binding(exe)
    for phase in ("edit", "verify"):
        folder = lab / phase
        folder.mkdir()
        env = nx_process.environment(exe.parent.parent, folder)
        before = digest(copy)
        env.update(NXAK_NATIVE_KIND=kind, NXAK_NATIVE_LAB=str(lab), NXAK_NATIVE_PHASE=phase, NXAK_NATIVE_SHA256=before)
        if binding != background.runner_binding(exe):
            raise RuntimeError("runner changed")
        with (folder / "journal.log").open("xb") as log:
            code = subprocess.run([str(exe), str(HERE / "verify_native702.py")],
                                  env=env, cwd=folder, stdin=subprocess.DEVNULL,
                                  stdout=log, stderr=subprocess.STDOUT, timeout=600).returncode
        receipt = lab / (phase + ".json")
        if code or not receipt.exists() or (lab / (phase + "-error.txt")).exists():
            raise RuntimeError("inspect isolated " + phase + " logs")
        if digest(source) != original or (digest(copy) == before) != (phase == "verify"):
            raise RuntimeError("unexpected file change")
        data = json.loads(receipt.read_bytes())["after" if phase == "edit" else "reopened"]
        target = math.pi / 4 * (112**2 * 16 + 48**2 * 16 - 24**2 * 32)
        if kind == "native_shaft":
            target = math.pi / 4 * (64**2 * 12 + 48**2 * 36 + 36**2 * 40 - 18**2 * 80 - 26**2 * 8)
        if not math.isclose(data["volume_mm3"], target, abs_tol=.001, rel_tol=1e-6):
            raise RuntimeError("changed volume mismatch")
        print(phase, data["volume_mm3"], digest(copy), flush=True)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(allow_abbrev=False)
    for option in ("package", "root", "home"):
        cli.add_argument("--" + option, type=Path, required=True)
    cli.add_argument("--kind", choices=("native_hub", "native_shaft"), default="native_hub")
    cli.add_argument("--existing-fixture", action="store_true",
                     help="reuse isolated verification output only; never resubmit a job")
    cli.add_argument("--lab", default="association", help="new child directory name")
    args = cli.parse_args()
    if not re.fullmatch("[a-zA-Z][a-zA-Z0-9_-]{0,40}", args.lab):
        cli.error("invalid lab name")
    package = args.package.resolve(strict=True)
    root = args.root.resolve(strict=True)
    home = args.home.resolve()
    if not args.existing_fixture:
        asyncio.run(verify_compound69.run(package, root, home, None, suite=args.kind))
    phases(package, root, home, home / args.lab, args.kind)
