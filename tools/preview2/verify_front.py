"""Opt-in real NXOpen preview verification in a disposable standalone host."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
V2 = (HERE if (HERE / "v2").is_dir() else HERE.parents[1]) / "v2"
HARNESS = HERE
SHAFT = False
EXPECTED = {
    "restricted": "invalid",
    "normal": "rolled_back_preview",
    "switch": "rollback_uncertain",
    "expiry": "rolled_back_stopped",
    "fail": "rolled_back_failed_InvalidOperationException",
}


def compile_host(root, folder):
    compiler = Path(os.environ["WINDIR"]) / "Microsoft.NET/Framework64/v4.0.30319/csc.exe"
    managed = root / "NXBIN/managed"
    p9 = V2 / "p9"
    dll = folder / "NxakPreview037.dll"
    exe = folder / "TestHost.exe"
    common = [compiler, "/nologo", "/platform:x64"]
    refs = ["/r:" + str(managed / name) for name in
            ("NXOpen.dll", "NXOpen.Utilities.dll", "NXOpen.UF.dll")]
    for args in (
        ["/define:NXAK_PREVIEW,NXAK_SHAFT_PREVIEW" if SHAFT else "/define:NXAK_PREVIEW", "/target:library", "/out:" + str(dll),
         "/r:System.Windows.Forms.dll", *refs, V2 / "resident/Bridge.cs",
         p9 / "Writer.cs", p9 / "NxModel.cs", p9 / "Plugin.cs"],
        ["/out:" + str(exe), "/r:" + str(dll), p9 / "TestHost.cs"],
    ):
        subprocess.run(common + args, cwd=folder, check=True, timeout=60,
                       creationflags=subprocess.CREATE_NO_WINDOW)
    return exe


def profile_for(host, folder):
    source = folder / "profile.txt"
    deadline = time.monotonic() + 60
    while host.poll() is None and time.monotonic() < deadline:
        if source.is_file() and source.stat().st_size == 27:
            return source.read_text(encoding="ascii")
        time.sleep(.05)
    raise RuntimeError("isolated NX host unavailable")


def exercise(host, root, folder, mode, dispatch, compare_part):
    from p9.client import Writer

    profile = profile_for(host, folder)
    writer = Writer(root, profile)
    status = writer.status()
    if (status.get("session_pid") != host.pid or status.get("preview_only") is not True
            or status.get("seq") != 0 or status.get("bodies") != 0 or status.get("locked") is not False):
        raise RuntimeError("expected a fresh isolated preview-only writer")
    try:
        if mode == "restricted":
            # Only against the isolated, empty test host checked above.
            for seq, (command, steps) in enumerate((
                ("keep", [{"shape": "flange"}]),
                ("preview", [{"shape": "box", "l": 2, "w": 2, "h": 2}] if SHAFT else [{"shape": "shaft"}]),
                ("preview", [{"shape": "flange"}] * 2),
            )):
                key = "%032x" % (seq + 1)
                writer.submit(key, seq, command, steps)
                deadline = time.monotonic() + 10
                while writer.recover(seq)["state"] == "unconfirmed" and time.monotonic() < deadline:
                    time.sleep(.05)
                now = writer.status()
                if (writer.recover(seq)["state"] != "invalid" or now["bodies"] != 0
                        or now["remaining"] != 150 or now["seq"] != seq + 1):
                    raise RuntimeError("restricted command accepted")
        def call(args):
            return subprocess.run(
                [sys.executable, "-I", "-S", "-B", *args], cwd=folder,
                env=dict(os.environ, USERPROFILE=str(folder)), stdout=subprocess.PIPE,
                timeout=90, creationflags=subprocess.CREATE_NO_WINDOW)
        if mode == "restricted":
            pass
        elif dispatch:
            model = dispatch == "model"
            script = V2 / "model.py" if model else HERE / "dispatch.py"
            args = [script, "preview", HERE / ("shaft.json" if SHAFT else "flange.json"), "--root", root]
            ready = json.loads(call(args).stdout)
            if ready["status"] != "prepared" or (ready["plan"] if model else ready)["pid"] != host.pid:
                raise RuntimeError("did not select the isolated grant")
            result = call([*args, "--approve", ready["approval" if model else "fingerprint"]])
            response = json.loads(result.stdout)
            if model and response.get("status") == "rolled_back":
                response = response["dispatch"]
            if mode == "normal" and result.returncode == 0:
                print("measured", response["receipt"]["measured"])
        else:
            result = call([HERE / "front.py", "preview", HERE / ("shaft.json" if SHAFT else "flange.json"),
                           "--root", root, "--profile", profile, "--allow-preview"])
    finally:
        # Expiry closes the bridge during the write. Never resubmit the preview.
        if mode != "expiry" and writer.release().get("release_requested") is not True:
            raise RuntimeError("host release not confirmed")
    if host.wait(timeout=30) != 0:
        raise RuntimeError("host exit failed")
    if mode == "restricted":
        return
    expected = (0, "rolled_back") if mode == "normal" else (3, "uncertain")
    actual = result.returncode, json.loads(result.stdout).get("status")
    if actual != expected:
        raise RuntimeError("unexpected preview result: %r" % (actual,))
    if compare_part is not None:
        sys.path.insert(0, str(HERE))
        sys.path.insert(1, str(HARNESS))
        import check_part
        report = check_part.check((HERE / ("shaft.json" if SHAFT else "flange.json")).read_bytes(), root, compare_part,
                                  front=response["receipt"]["measured"])
        if report["status"] != "verified" or not report["compared_front"]:
            raise RuntimeError("cross-engine comparison failed")
        if SHAFT:
            print("verified segments", report["segments"])
        else:
            print("verified holes", report["holes"])
    receipt = writer.recover(0)
    if receipt["state"] != EXPECTED[mode] or (writer.folder / "1.reserved").exists():
        raise RuntimeError("expected one preview with matching host outcome")
    if mode == "switch":
        if receipt.get("locked") is not True or receipt.get("manual_review") is not True:
            raise RuntimeError("switch must lock the writer for manual review")
    elif receipt["bodies"] != 0 or len(receipt["steps"]) != (0 if mode == "fail" else 1):
        raise RuntimeError("unexpected rollback receipt")


def verify(root, mode, folder, dispatch=False, compare_part=None):
    exe = compile_host(root, folder)
    env = dict(os.environ, NXAK_P9_TEST=mode, UGII_BASE_DIR=str(root),
               UGII_ROOT_DIR=str(root / "UGII") + os.sep,
               PATH=os.pathsep.join([str(root / "NXBIN"), str(root / "NXBIN/managed"), os.environ["PATH"]]))
    log = folder / "host.log"
    with log.open("xb") as stream, patch.object(Path, "home", return_value=folder):
        host = subprocess.Popen([exe], cwd=folder, env=env, stdout=stream, stderr=subprocess.STDOUT,
                                creationflags=subprocess.CREATE_NO_WINDOW)
        try:
            exercise(host, root, folder, mode, dispatch, compare_part)
            if host.wait(timeout=30) != 0: raise RuntimeError("NX host exit failed")
        finally:
            if host.poll() is None:
                try:
                    host.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    host.kill()
                    host.wait(timeout=10)
    report = log.read_bytes().splitlines()
    if mode == "switch":
        if (b"otherSelected=True otherBodies=0 otherFeatures=0" not in report
                or not any(row.startswith(b"closed=True bodies=1 features=") for row in report)):
            raise RuntimeError("unexpected switch result")
    elif b"closed=True bodies=0 features=0" not in report:
        raise RuntimeError("expected closed host and empty test part")
    if any(folder.rglob("*.prt")) or any((folder / ".nxak-v2").glob("live-*.json")):
        raise RuntimeError("unexpected saved part or live endpoint")


def main():
    global HERE, V2, SHAFT
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--mode", choices=EXPECTED, default="normal")
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--model-package", type=Path, help="trusted extracted V2 model package root")
    group.add_argument("--dispatch", action="store_true", help="use the two-phase dispatcher")
    parser.add_argument("--compare-part", type=Path)
    parser.add_argument("--shaft", action="store_true", help="test the opt-in shaft preview build")
    args = parser.parse_args()
    if args.shaft and args.model_package is None:
        parser.error("--shaft requires --model-package")
    SHAFT = args.shaft
    if args.model_package is not None:
        root = args.model_package
        if (not root.is_absolute() or root.drive.startswith(chr(92)) or root.resolve(strict=True) != root
                or not (root / "v2/model.py").is_file()):
            parser.error("select a trusted local model package and a model dispatch mode")
        HERE, V2 = root / "tools/preview2", root / "v2"
        args.dispatch = "model"
    if args.compare_part and (not args.dispatch or args.mode != "normal" or not args.compare_part.is_absolute()):
        parser.error("comparison requires --dispatch or --model-package with --mode normal and an absolute PRT path")
    if os.name != "nt" or not args.root.is_absolute() or args.root.drive.startswith("\\\\"):
        parser.error("select an absolute local NX installation on Windows")
    root = args.root.resolve(strict=True)
    sys.path.insert(0, str(V2))
    with tempfile.TemporaryDirectory(prefix="nxak-front-") as temp:
        verify(root, args.mode, Path(temp).resolve(), args.dispatch, args.compare_part)
    print("PASS", args.mode, EXPECTED[args.mode], "no saved part or live endpoint")


if __name__ == "__main__":
    main()
