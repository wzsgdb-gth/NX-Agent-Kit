"""Check WorkBuddy --live in one private stdio session.

--simulate uses a loopback test double, never starts NX. --part uses the
approved U-bracket copy and a single licensed background Journal. Neither
mode attaches to a foreground session or changes an installed client.
"""
import argparse
import asyncio
from contextlib import asynccontextmanager
import json
import math
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import threading
from types import SimpleNamespace

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from verify_release_listener import BOOT, FIXTURE, JOURNAL
from verify_workbuddy import require

BASE = {"nx_status", "nx_toolbox", "nx_background_status", "nx_background_result"}
LIVE = {"nx_list_bodies", "nx_check_body", "nx_release"}
VOLUME = (220 - math.pi) * 5
AREA = 890 + 8 * math.pi
BOX = [0, 0, 0, 20, 15, 5]


async def call(client, name, **arguments):
    reply = await client.call_tool(name, arguments)
    require(not reply.isError and isinstance(reply.structuredContent, dict), name + " failed")
    return reply.structuredContent


async def menu(client, connected):
    from migration_schema import compare

    result = await client.list_tools()
    expected = BASE | LIVE if connected else BASE
    names = [tool.name for tool in result.tools]
    require(not result.nextCursor and sorted(names) == sorted(expected), "unexpected live menu")
    if connected:
        entries = json.loads((HERE.parents[1] / "docs/tools.json").read_text(encoding="utf8"))
        schemas = {item["name"]: item["inputSchema"] for item in entries if item["name"] in LIVE}
        for tool in result.tools:
            if tool.name in LIVE:
                require(compare(schemas[tool.name], tool.inputSchema)["equal"],
                        "incompatible input for " + tool.name)
    for name in ("nx_status", "nx_toolbox"):
        info = await call(client, name)
        require(info["connected"] is connected, name + " disagrees with menu")
        if connected:
            require(info["work_part"] is True, "missing private work part")
        if name == "nx_toolbox":
            require(sorted(info["visible"]) == sorted(expected), "toolbox disagrees with list")


async def offline(client, reference):
    await menu(client, False)
    for name in sorted(LIVE):
        args = {"body_id": reference} if name == "nx_check_body" else {}
        require((await client.call_tool(name, args)).isError, "offline tool available: " + name)


def near(actual, expected):
    return type(actual) in (int, float) and math.isclose(actual, expected, rel_tol=0, abs_tol=0.001)


async def inspect(client):
    await menu(client, True)
    listing = await call(client, "nx_list_bodies")
    entity, = listing["objects"]
    require(listing["status"] == "success" and entity["kind"] == "body", "unexpected listing")
    ref = entity["id"]
    require(isinstance(ref, str) and ref and entity["part_id"], "missing body reference")
    data = await call(client, "nx_check_body", body_id=ref, expected_volume=VOLUME)
    require(data["volume_matches"] is True and near(data["volume_mm3"], VOLUME)
            and near(data["expected_volume_mm3"], VOLUME) and near(data["area_mm2"], AREA)
            and data["face_count"] == 11 and data["edge_count"] == 26,
            "wrong U-bracket measurement")
    for key, numbers in (("bbox_mm", BOX), ("size_mm", BOX[3:])):
        require(all(near(a, b) for a, b in zip(data[key], numbers, strict=True)), key)
    mismatch = await call(client, "nx_check_body", body_id=ref,
                          expected_volume=VOLUME + 1, tolerance=0.001)
    require(mismatch["volume_matches"] is False, "volume mismatch not detected")
    reply = await call(client, "nx_release")
    require(reply["status"] == "success" and reply["release_requested"] is True
            and reply["model_modified"] is False, "release not acknowledged")
    return ref, {k: data[k] for k in ("volume_mm3", "area_mm2", "face_count", "edge_count")}


@asynccontextmanager
async def simulated(state, expected):
    import channel
    import nxak2_journal

    part = SimpleNamespace(Tag=10, Bodies=[SimpleNamespace(Tag=11, Name="bracket")])
    session = SimpleNamespace(Parts=SimpleNamespace(Work=part))

    def dispatch(method):
        if method == "nx_measure":
            body = dict(id="11", bounds_mm=BOX, volume_mm3=VOLUME, area_mm2=AREA,
                        face_count=11, edge_count=26)
            return dict(part_id="10", bodies=[body], snapshot="a" * 64)
        return nxak2_journal.inspect_session(session, method)

    stop = threading.Event()
    task = asyncio.create_task(asyncio.to_thread(channel.host, state, dispatch, seconds=30,
                                                  stop=stop, installation_id=expected))
    try:
        async with asyncio.timeout(5):
            while not state.exists() or not state.stat().st_size:
                if task.done():
                    await task
                    raise RuntimeError("test listener exited early")
                await asyncio.sleep(0.02)
        yield session, stop
        await asyncio.wait_for(asyncio.shield(task), 5)
    finally:
        stop.set()
        await task


@asynccontextmanager
async def licensed(state, expected, v2, root, part):
    import solid_capture as capture

    files = capture.files
    before = files._snapshot(part)
    require(before[-1] == FIXTURE, "expected original 07.37 U-bracket")
    runner, stamp = files._runner_stamp(root)
    folder = state.parent.parent
    source = folder / "input.prt"
    capture._copy(part, source)
    copy = files._snapshot(source)
    require(copy[-1] == FIXTURE, "fixture copy mismatch")
    for name in ("channel", "engineering", "nxak2_journal", "solid_journal", "solid_ops", "workshop"):
        capture._copy(v2 / (name + ".py"), folder / (name + ".py"))
    capture._copy(v2.parent / "tools/preview2/measure_journal.py", folder / "measure_journal.py")
    journal = folder / "listener.py"
    journal.write_text(JOURNAL, encoding="ascii")
    profile = folder / "NXProfile"
    profile.mkdir()
    env = capture.nx_process.environment(root, folder)
    env.update(NXAK_LOAD_ENUM=files.load_enum(root), NXAK_PRT_HASH=FIXTURE,
               NXAK_EXPECTED_INSTALL=expected, UGII_USER_PROFILE_DIR=str(profile),
               HOME=str(folder), USERPROFILE=str(folder))

    def verify():
        require(files._snapshot(part) == before and files._snapshot(source) == copy
                and files._runner_stamp(root) == (runner, stamp), "listener input changed")

    verify()
    proc = await asyncio.create_subprocess_exec(
        str(runner), str(journal), cwd=folder, env=env, stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    try:
        async with asyncio.timeout(90):
            while not state.exists() or not state.stat().st_size:
                require(proc.returncode is None, "NX exited before listener startup")
                await asyncio.sleep(0.05)
        yield
    finally:
        try:
            await asyncio.wait_for(proc.wait(), timeout=60)
        except TimeoutError:
            if proc.returncode is None:
                proc.kill()
                await proc.wait()
            raise
        finally:
            verify()
    require(proc.returncode == 0 and (folder / "clean-exit").is_file(), "unclean Journal exit")


async def lifecycle(client, state, expected):
    # Keep body tags identical so refusing old references depends on the binding.
    async with simulated(state, expected) as (session, stop):
        await menu(client, True)
        ref = (await call(client, "nx_list_bodies"))["objects"][0]["id"]
        session.Parts.Work = SimpleNamespace(Tag=20, Bodies=session.Parts.Work.Bodies)
        require((await client.call_tool("nx_check_body", {"body_id": ref})).isError,
                "reference survived a work part switch")
        await menu(client, True)
        require((await client.call_tool("nx_check_body", {"body_id": ref})).isError,
                "reference recovered after refresh")
        session.Parts.Work = SimpleNamespace(Tag=10, Bodies=session.Parts.Work.Bodies)
        await menu(client, True)
        await call(client, "nx_list_bodies")
        stop.set()
    # No intervening tools/list. The previous session must not release its successor.
    async with simulated(state, expected):
        require((await client.call_tool("nx_release", {})).isError,
                "stale release accepted on a replacement listener")
        await menu(client, True)
        await call(client, "nx_release")
    require(not state.exists(), "replacement listener was not released")


async def exercise(package, root, part, folder):
    v2 = (package / "v2").resolve(strict=True)
    sys.path.insert(0, str(v2))
    from engineering import installation_id

    expected = installation_id(root)
    state = folder / ".nxak-v2" / "live-default.json"
    state.parent.mkdir(mode=0o700)
    args = ["-I", "-B", "-c", BOOT, str(v2 / "workbuddy_runtime.py"), "--root", str(root), "--live"]
    home = dict.fromkeys(("HOME", "USERPROFILE", "TEMP", "TMP", "APPDATA", "LOCALAPPDATA"),
                         str(folder))
    params = StdioServerParameters(command=sys.executable, args=args, cwd=folder, env=home)
    async with stdio_client(params) as streams, ClientSession(*streams) as client:
        async with asyncio.timeout(30):
            await client.initialize()
            await offline(client, "missing")
        listener = simulated(state, expected) if part is None else licensed(state, expected, v2, root, part)
        async with listener:
            async with asyncio.timeout(25):
                ref, measured = await inspect(client)
        require(not state.exists(), "listener still published after release")
        async with asyncio.timeout(10):
            await offline(client, ref)
        if part is None:
            async with asyncio.timeout(20):
                await lifecycle(client, state, expected)
    return dict(simulated_restart_and_switch=part is None, scope="simulation" if part is None else "isolated_background_journal",
                menu_counts=[len(BASE), len(BASE | LIVE), len(BASE)], inputs_verified=sorted(LIVE),
                measured=measured, volume_mismatch_detected=True, released=True,
                post_release_rejected=True, foreground_verified=False, nx_verified=part is not None)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(allow_abbrev=False)
    for key in ("package", "root"):
        parser.add_argument("--" + key, type=Path, required=True)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--part", type=Path)
    mode.add_argument("--simulate", action="store_true")
    opts = parser.parse_args()
    with TemporaryDirectory(prefix="nxak-wb-live-") as temp:
        result = asyncio.run(exercise(opts.package, opts.root.resolve(strict=True),
                                      opts.part, Path(temp).resolve()))
    print(json.dumps(result, allow_nan=False))
