"""Developer acceptance of the MVP input adapter using a private NX Journal.

One fixed U-bracket copy, standard release_mcp stdio and the actual 30-second
nxak2_journal listener in a new background process. No foreground session,
live user profile, manual task approval, resident DLL or save operation.
"""
import argparse
import asyncio
import json
import math
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client


FIXTURE = "22f7b3a450cf0f2fe96781f3e9a3a78ba6a8c9633814eb936736907247f1bfef"
TOOLS = ("nx_status", "nx_list_bodies", "nx_check_body", "nx_release")

# Only redirect Path.home in the disposable NX process, after startup. NX's
# normal Windows profile must remain available during runtime initialization.
JOURNAL = """
import os
from pathlib import Path
import sys
from unittest.mock import patch
import NXOpen
import NXOpen.UF

folder = Path(__file__).resolve().parent
sys.path.insert(0, str(folder))
import channel
import engineering
import measure_journal
import nxak2_journal
import solid_journal
import workshop

source = folder / "input.prt"
solid_journal._check_input(source, os.environ["NXAK_PRT_HASH"])
session = NXOpen.Session.GetSession()
policy = measure_journal.no_components_value(
    NXOpen.LoadOptions.LoadComponents, os.environ["NXAK_LOAD_ENUM"])
part = solid_journal._open(session.Parts, source, policy, NXOpen.BasePart.Units.Millimeters)
if workshop.is_modified(NXOpen, part):
    raise ValueError("unexpected modified part")
engineering.require_installation(os.environ["NXAK_EXPECTED_INSTALL"])
with patch.object(Path, "home", return_value=folder):
    state = channel.state_path("default")
    if state != folder / ".nxak-v2" / "live-default.json" or state.resolve() != state or state.exists():
        raise ValueError("expected a new isolated channel")
    nxak2_journal.main()
    if state.exists():
        raise RuntimeError("listener did not release")
if (session.Parts.Work.Tag != part.Tag or session.Parts.Display.Tag != part.Tag
        or workshop.is_modified(NXOpen, part)):
    raise RuntimeError("working part changed")
solid_journal._check_input(source, os.environ["NXAK_PRT_HASH"])
(folder / "clean-exit").touch(exist_ok=False)
"""

# Check the child home before importing any MCP handlers or opening a channel.
BOOT = """import runpy, sys
from pathlib import Path
if Path.home().resolve() != Path.cwd().resolve():
    raise RuntimeError("MCP home isolation failed")
sys.argv.pop(0)
runpy.run_path(sys.argv[0], run_name="__main__")
"""


async def inspect(client):
    async def call(name, **args):
        result = await client.call_tool(name, args)
        if result.isError or not isinstance(result.structuredContent, dict):
            raise RuntimeError(name + " failed")
        return result.structuredContent

    status = await call("nx_status")
    if status.get("connected") is not True or status.get("work_part") is not True:
        raise RuntimeError("expected the test work part")
    listing = await call("nx_list_bodies")
    if listing["status"] != "success" or len(listing["objects"]) != 1:
        raise RuntimeError("expected one body in the test copy")
    entity = listing["objects"][0]
    if entity["kind"] != "body":
        raise RuntimeError("unexpected object type")
    volume = (220 - math.pi) * 5
    check = await call("nx_check_body", body_id=entity["id"], expected_volume=volume)
    body, = check["bodies"]
    if (check["part_id"] != entity["part_id"] or body["id"] != entity["id"]
            or check["within_tolerance"] is not True
            or not math.isclose(body["volume_mm3"], volume, rel_tol=0, abs_tol=0.001)
            or not math.isclose(body["area_mm2"], 890 + 8 * math.pi, rel_tol=0, abs_tol=0.001)
            or body["face_count"] != 11 or body["edge_count"] != 26
            or not all(math.isclose(a, b, rel_tol=0, abs_tol=0.001) for a, b in
                       zip(body["bounds_mm"], [0, 0, 0, 20, 15, 5], strict=True))):
        raise RuntimeError("wrong U-bracket measurement")
    mismatch = await call("nx_check_body", body_id=entity["id"], expected_volume=volume + 1)
    if mismatch["within_tolerance"] is not False or mismatch["snapshot"] != check["snapshot"]:
        raise RuntimeError("unexpected tolerance or changing snapshot")
    release = await call("nx_release")
    if release.get("release_requested") is not True or release.get("model_modified") is not False:
        raise RuntimeError("listener did not acknowledge release")
    return {key: value for key, value in body.items() if key != "id"}


async def exercise(v2, root, folder, runner, journal, env):
    state = folder / ".nxak-v2" / "live-default.json"
    state.parent.mkdir(mode=0o700)
    args = ["-I", "-B", "-c", BOOT, str(v2 / "release_mcp.py"), "--root", str(root)]
    for name in TOOLS:
        args.extend(["--only", name])
    home = dict.fromkeys(("HOME", "USERPROFILE", "APPDATA", "LOCALAPPDATA", "TEMP", "TMP"),
                         str(folder))
    params = StdioServerParameters(command=sys.executable, args=args, cwd=folder, env=home)
    async with stdio_client(params) as streams, ClientSession(*streams) as client:
        async with asyncio.timeout(30):
            await client.initialize()
            menu = await client.list_tools()
            if menu.nextCursor or sorted(t.name for t in menu.tools) != sorted(TOOLS):
                raise ValueError("unexpected release menu")
        proc = await asyncio.create_subprocess_exec(
            str(runner), str(journal), cwd=folder, env=env, stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        try:
            async with asyncio.timeout(90):
                while not state.is_file() or not state.stat().st_size:
                    if proc.returncode is not None:
                        raise RuntimeError("NX stopped before listener startup: %s" % proc.returncode)
                    await asyncio.sleep(0.05)
            async with asyncio.timeout(25):
                report = await inspect(client)
        finally:
            # Even on a failed check allow the Journal to reach its own timeout.
            try:
                await asyncio.wait_for(proc.wait(), timeout=60)
            except TimeoutError:
                if proc.returncode is None:
                    proc.kill()
                    await proc.wait()
                raise
        if proc.returncode or state.exists() or not (folder / "clean-exit").is_file():
            raise RuntimeError("unclean Journal exit")
        async with asyncio.timeout(10):
            if not (await client.call_tool("nx_status", {})).isError:
                raise RuntimeError("channel still available after release")
        return report


def run(package, root, part):
    v2 = package.resolve(strict=True) / "v2"
    sys.path.insert(0, str(v2))
    import solid_capture as capture
    from engineering import installation_id

    files = capture.files
    before = files._snapshot(part)
    if before[-1] != FIXTURE:
        raise ValueError("expected the original 07.37 U-bracket")
    runner, stamp = files._runner_stamp(root)
    with TemporaryDirectory(prefix="nxak-listener-") as temp:
        folder = Path(temp).resolve()
        source = folder / "input.prt"
        capture._copy(part, source)
        copy = files._snapshot(source)
        if copy[-1] != FIXTURE:
            raise ValueError("fixture copy mismatch")
        for name in ("channel", "engineering", "nxak2_journal", "solid_journal",
                     "solid_ops", "workshop"):
            capture._copy(v2 / (name + ".py"), folder / (name + ".py"))
        capture._copy(v2.parent / "tools/preview2/measure_journal.py", folder / "measure_journal.py")
        journal = folder / "listener.py"
        journal.write_text(JOURNAL, encoding="ascii")
        env = capture.nx_process.environment(root, folder)
        env.update(NXAK_LOAD_ENUM=files.load_enum(root), NXAK_PRT_HASH=FIXTURE,
                   NXAK_EXPECTED_INSTALL=installation_id(root))

        def verify():
            if (files._snapshot(part) != before or files._snapshot(source) != copy
                    or files._runner_stamp(root) != (runner, stamp)):
                raise ValueError("listener input changed")

        verify()
        try:
            report = asyncio.run(exercise(v2, root, folder, runner, journal, env))
        finally:
            verify()
        return dict(scope="isolated_background_journal", tools=TOOLS, measured=report,
                    volume_mismatch_detected=True, released=True, post_release_rejected=True,
                    unchanged=True, foreground_verified=False)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(allow_abbrev=False)
    for key in ("package", "root", "part"):
        parser.add_argument("--" + key, type=Path, required=True)
    print(json.dumps(run(**vars(parser.parse_args())), allow_nan=False))
