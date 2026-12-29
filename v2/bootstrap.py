"""External Python launcher for V2. No system installs or edits to client profiles."""

import argparse
import json
import os
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
MARKER = ".nxak-managed-v2"


def run(command):
    subprocess.run([str(item) for item in command], cwd=HERE, check=True)


def location():
    env = HERE / ".venv"
    if env.is_symlink() or env.resolve() != env:
        raise ValueError("V2 .venv must be a local directory")
    python = env / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    return env, python


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "action",
        choices=("check", "install", "profile", "test", "retire", "manager"),
        nargs="?",
        default="check",
    )
    parser.add_argument(
        "--root",
        type=Path,
        help="trusted NX installation, required only for ambiguous selection",
    )
    args = parser.parse_args()
    env, python = location()
    marker = env / MARKER
    stamp = datetime.now(UTC).strftime("%Y%m%d-%H%M%S-%f")
    if args.action == "retire":
        if (
            marker.is_symlink()
            or not marker.is_file()
            or marker.read_bytes() != b"NXAK2"
        ):
            raise ValueError(
                "only environments created by this installer can be retired"
            )
        dest = HERE / (".venv.retired-" + stamp)
        if dest.exists() or dest.is_symlink():
            raise ValueError("retirement destination already exists")
        env.rename(dest)
        print(
            "V2 environment moved to",
            dest.name,
            "; remove the V2 entries in the client.",
        )
        return
    if args.action == "install":
        if sys.version_info[:2] != (3, 12):
            raise ValueError("use the external Python 3.12 launcher")
        if not env.exists():
            run([sys.executable, "-I", "-m", "venv", env])
            with marker.open("xb") as f:
                f.write(b"NXAK2")
        if not python.is_file() or not (env / "pyvenv.cfg").is_file():
            raise ValueError("incomplete .venv, inspect it before continuing")
        run(
            [
                python,
                "-I",
                "-c",
                "import sys; sys.exit(0 if sys.prefix != sys.base_prefix and sys.version_info[:2] == (3,12) else 1)",
            ]
        )
        run(
            [
                python,
                "-I",
                "-m",
                "pip",
                "--require-virtualenv",
                "install",
                "-r",
                HERE / "requirements.txt",
            ]
        )
        run([python, "-I", "-m", "pip", "check"])
        run([python, "-I", "-c", "from mcp.server.fastmcp import FastMCP"])
        print(
            "V2 installed. Run profile to generate a verified configuration.",
            flush=True,
        )
    if args.action == "manager":
        if not python.is_file():
            raise ValueError("install V2 first (menu option 2)")
        if args.root:
            parser.error("select the installation in the manager")
        run([python, HERE / "manager.py"])
        return
    if args.action == "test":
        if not python.is_file():
            raise ValueError("install V2 first")
        run([python, "-m", "unittest", "discover", "-s", "tests", "-v"])
        return
    if args.action == "profile" and not python.is_file():
        raise ValueError("install V2 first")
    cmd = [python if python.is_file() else sys.executable, HERE / "adapt.py"]
    if args.root:
        cmd.extend(["--root", args.root.resolve(strict=True)])
    if args.action == "profile":
        output = Path.home() / ".nxak-v2"
        output.mkdir(mode=0o700, exist_ok=True)
        if output.resolve() != output.absolute():
            raise ValueError("redirected profile directory")
        target = output / ("client-" + stamp + ".local.json")
        run([*cmd, "--verify", "--write", target])
        print("Import the generated mcpServers entries from", target)
    else:
        print(json.dumps({"v2_environment": python.is_file()}), flush=True)
        run(cmd)


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, subprocess.CalledProcessError) as error:
        print("V2 launcher failed:", error, file=sys.stderr)
        raise SystemExit(2)
