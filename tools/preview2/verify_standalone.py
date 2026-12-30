"""Opt-in standalone NX check. Not included in the trial archive."""
import argparse
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import diagnose as diag
import bridge_probe as probe


def wait_for(proc, path):
    deadline = time.monotonic() + 45
    while not path.is_file():
        if proc.poll() is not None or time.monotonic() > deadline:
            raise RuntimeError("host unavailable: " + path.name)
        time.sleep(.05)


def check(row, unit, folder):
    root = Path(row["root"])
    build = probe.build(row, folder)
    dll = Path(build["dll"])
    cwd = dll.parent
    _, compiler, nx, util, *_ = probe.inputs(row)
    exe = cwd / "DiagnosticHost.exe"
    subprocess.run([str(compiler), "/nologo", "/platform:x64", "/out:" + str(exe),
                    "/r:" + str(dll), "/r:" + str(nx), "/r:" + str(util),
                    str(Path(__file__).resolve().with_name("DiagnosticHost.cs"))],
                   cwd=cwd, check=True, timeout=45)
    env = dict(os.environ, UGII_BASE_DIR=str(root), UGII_ROOT_DIR=str(root / "UGII") + os.sep,
               PATH=os.pathsep.join([str(nx.parent.parent), str(nx.parent), os.environ["PATH"]]))
    with subprocess.Popen([str(exe), unit], cwd=cwd, env=env,
                          creationflags=subprocess.CREATE_NO_WINDOW) as proc:
        try:
            wait_for(proc, cwd / "ready")
            with patch.object(Path, "home", return_value=cwd):
                def read():
                    return diag.diagnose(row, proc.pid)["foreground"]
                first = read()
                if not first["connected"] or first["work_part"] is not False:
                    raise RuntimeError(first)
                (cwd / "create").touch()
                wait_for(proc, cwd / "created")
                for _ in range(2):
                    result = read()
                    if (result.get("units") != unit or result.get("body_count") != 0
                            or result["next_action"] != "read_only_ready"):
                        raise RuntimeError(result)
        finally:
            (cwd / "done").touch()
            proc.wait(timeout=45)
    if proc.returncode or list((cwd / ".nxak-v2").glob("live-res*.json")) or list(cwd.glob("*.prt")):
        raise RuntimeError("unexpected exit or leftovers")
    print("PASS", unit, "empty session, two complete reads, clean shutdown")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", type=Path, required=True)
    args = parser.parse_args()
    row, _, _ = probe.detect(args.root, separate=True)
    if not args.root.is_absolute() or not row or Path(row["root"]) != args.root.resolve():
        raise ValueError("select trusted NX root")
    with tempfile.TemporaryDirectory() as tmp:
        for unit in ("mm", "in"):
            check(row, unit, Path(tmp).resolve())
