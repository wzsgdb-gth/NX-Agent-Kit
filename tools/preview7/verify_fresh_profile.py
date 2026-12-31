"""Verify an installed V2 in a disposable home without loading any real client profile."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import tempfile


def require(value, message):
    if not value:
        raise ValueError(message)


def verify(package, root, alternate):
    code = package.resolve(strict=True) / "v2"
    python = code / ".venv/Scripts/python.exe"
    require((python.parents[1] / ".nxak-managed-v2").read_bytes() == b"NXAK2", "managed install required")
    root = root.resolve(strict=True)
    with tempfile.TemporaryDirectory(prefix="nxak-profile-") as tmp:
        home = Path(tmp).resolve()
        env = dict(os.environ, HOME=str(home), USERPROFILE=str(home), HOMEDRIVE=home.drive,
                   HOMEPATH=str(home)[len(home.drive):], PYTHONIOENCODING="utf-8")
        def invoke(*args, status=0):
            proc = subprocess.run([python, "-I", "-B", *args], cwd=code, timeout=150,
                                  env=env, capture_output=True, stdin=subprocess.DEVNULL)
            require(proc.returncode == status, f"{args[0]} returned {proc.returncode}, expected {status}")
            return json.loads(proc.stdout)

        demo = invoke("-c", "import sys,runpy;sys.path.insert(0,'.');runpy.run_path('background_batch.py',run_name='__main__')",
                      "examples/profile-parts.json")
        shapes = [row["request"]["shape"] for row in demo["items"]]
        require(shapes == ["plate", "extrude", "revolve", "arc_extrude"], "example mismatch")
        first = invoke("bootstrap.py", "candidate", "--root", root)
        profile = Path(first["profile"])
        require(profile.parent.parent == home / ".nxak-v2" and first["status"] == "staged",
                "profile not in private home")
        command = ["nx_profile_candidate.py", "--require", "background", "--root", root]
        good = invoke(*command, "--check", profile.parent)
        require(good["status"] == "verified" and good["verification"]["ok"], "initial profile failed")
        original = profile.read_bytes()
        altered = original + b" "
        profile.write_bytes(altered)
        drift = invoke(*command, "--check", profile.parent, status=2)
        require(drift["status"] == "drift" and drift["differences"] == {profile.name: "changed"},
                "drift not detected")
        repaired = home / "repaired"
        result = invoke(*command, "--repair", profile.parent, "--out", repaired)
        require(result["status"] == "staged" and profile.read_bytes() == altered,
                "repair changed input")
        checked = invoke(*command, "--check", repaired)
        require(checked["status"] == "verified" and checked["build"] == first["build"], "repair invalid")
        builds = [first["build"]]
        if alternate:
            alt = invoke("nx_profile_candidate.py", "--require", "background", "--root",
                         alternate.resolve(strict=True), "--out", home / "alternate")
            require(alt["status"] == "staged" and alt["build"] != builds[0]
                    and alt["verification"]["ok"], "alternate failed")
            builds.append(alt["build"])
        require(profile.read_bytes() == altered, "old candidate changed")
        return dict(builds=builds, services=good["servers"], examples=shapes, drift_detected=True,
                    repair_verified=True, original_preserved=True, client_changed=False, nx_started=False)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(allow_abbrev=False)
    cli.add_argument("--package", required=True, type=Path)
    cli.add_argument("--root", required=True, type=Path)
    cli.add_argument("--alternate", type=Path)
    print(json.dumps(verify(**vars(cli.parse_args())), sort_keys=True))
