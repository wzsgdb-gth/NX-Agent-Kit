"""Run isolated NX batch fault checks against a previously built P9 TestHost.exe."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
from unittest.mock import patch

from p9.client import Writer


def wait_until(ready, proc):
    deadline = time.monotonic() + 40
    while not ready():
        if proc.poll() is not None or time.monotonic() > deadline:
            raise RuntimeError("Inspect isolated NX host before another test")
        time.sleep(.025)


def check(exe, test):
    root = Path(os.environ["UGII_BASE_DIR"])
    folder = Path(tempfile.mkdtemp(prefix="nx-" + test + "-", dir=exe.parent))
    env = dict(os.environ, NXAK_P9_TEST="pause" if test in ("stop", "release", "disconnect") else test)
    env["PATH"] = os.pathsep.join([str(root/"NXBIN"), str(root/"NXBIN/managed"), env["PATH"]])
    with (folder/"host.log").open("xb") as log, patch.object(Path, "home", return_value=folder):
        host = subprocess.Popen([exe], env=env, cwd=folder, stdout=log, stderr=log,
                                creationflags=subprocess.CREATE_NO_WINDOW)
        if test in ("stability", "layout"):
            assert host.wait(timeout=90)==0
            expected = "stable" if test == "stability" else "layout passed"
            assert expected + " bodies=0 features=0" in (folder/"host.log").read_text()
            print(test, "passed", flush=True)
            return
        source = folder/"profile.txt"
        wait_until(lambda: source.is_file() and source.stat().st_size == 27, host)
        w = Writer(root, source.read_text(encoding="ascii"))
        assert w.status()["session_pid"] == host.pid
        key = "a"*32
        group = [dict(shape="box", l=40, w=30, h=20)]*3
        if test == "disconnect":
            # The submitting process exits without reading its receipt.
            env["USERPROFILE"] = str(folder)
            subprocess.run([sys.executable, "-c",
                "from p9.client import Writer; from pathlib import Path; import sys; "
                "Writer(Path(sys.argv[1]),sys.argv[2]).submit('a'*32,0,'preview',"
                "[dict(shape='box',l=40,w=30,h=20)]*3)", str(root), w.profile],
                env=env, check=True, timeout=15)
            wait_until(lambda: (folder/"started").exists(), host)
            w = Writer(root, w.profile)
            assert w.recover(0)["state"] == "unconfirmed"
            (folder/"continue").touch()
        else:
            w.submit(key, 0, "keep", group)
        if test in ("stop", "release"):
            wait_until(lambda: (folder/"started").exists() and (folder/"started").stat().st_size, host)
            assert (folder/"started").read_text()=="1"
            if test == "stop":
                assert w.receipt(key, True)["stop_requested"]
            else:
                assert w.release()["release_requested"]
                wait_until(lambda: not (folder/".nxak-v2"/("live-"+w.profile+".json")).exists(), host)
            (folder/"continue").touch()
        wait_until(lambda: (w.folder/"0.json").is_file(), host)
        result = w.recover(0)
        assert result == w.receipt(key)
        print(test, result, flush=True)
        if test == "disconnect":
            assert w.status()["seq"] == 1
            assert len(result["steps"]) == 3
        if test not in ("release", "expiry"):
            w.release()
        assert host.wait(timeout=25)==0
        if test == "switch":
            assert result["state"]=="rollback_uncertain"
            assert result["locked"] and result["manual_review"]
            report = (folder/"host.log").read_text()
            assert "otherSelected=True otherBodies=0 otherFeatures=0" in report
            assert "bodies=1 " in report
        else:
            assert result["state"]==("rolled_back_failed_InvalidOperationException" if test=="fail"
                                     else "rolled_back_preview" if test=="disconnect"
                                     else "rolled_back_stopped")
            if test == "expiry":
                assert len(result["steps"]) == 1
                assert not (folder/".nxak-v2"/("live-"+w.profile+".json")).exists()
                assert Writer(root, w.profile).recover(0) == result
            assert result["bodies"]==0
    if test!="switch":
        assert "bodies=0 features=0" in (folder/"host.log").read_text()


if __name__=="__main__":
    if not __debug__:
        raise RuntimeError("Run without optimization")
    for case in ("layout", "stability", "expiry", "disconnect", "switch", "stop", "release", "fail"):
        check(Path(sys.argv[1]).resolve(strict=True), case)
