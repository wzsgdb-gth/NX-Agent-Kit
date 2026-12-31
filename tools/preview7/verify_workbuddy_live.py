"""Check WorkBuddy --live in one private stdio session.

--simulate uses a loopback test double, never starts NX. --part uses the
approved U-bracket copy and a single licensed background Journal. Neither
mode attaches to a foreground session or changes an installed client.
--integrated adds --inspect and --model, then stages one unapproved file
request under a disposable HOME after the listener has stopped.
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
    if reply.isError:
        text = " ".join(c.text for c in reply.content if c.type == "text")
        reason = next((s for s in ("Journal read failed", "work part changed", "timed out",
                                   "unavailable tool", "stale topology") if s in text), "tool error")
        raise ValueError(name + " failed (" + reason + ")")
    require(isinstance(reply.structuredContent, dict), name + " missing structured result")
    return reply.structuredContent


INSPECT = {
    "nx_list_features", "nx_list_sketches", "nx_list_drawing_sheets", "nx_feature_health",
    "nx_capabilities", "nx_list_faces", "nx_list_edges", "nx_edges", "nx_tree",
    "nx_list_attributes", "nx_list_drafting_views", "nx_list_dimensions", "nx_list_annotations",
}
SHAPES = {"nx_box", "nx_cone", "nx_cylinder", "nx_sphere", "nx_shaft", "nx_tube"}


def expected_names(connected, integrated):
    names = BASE | LIVE if connected else set(BASE)
    if integrated:
        from verify_workbuddy_sketch import V1_NAMES

        names |= V1_NAMES | SHAPES | {"discard_draft", "nx_task_status", "nx_save", "nx_new_part", "nx_export", "nx_import", "nx_create_drawing_sheet"}
        if connected:
            names |= INSPECT | {"nx_create_note", "nx_export_pdf", "nx_update_views"}
    return names


async def denied(client, name, **arguments):
    require((await client.call_tool(name, arguments)).isError, "unexpected success: " + name)


async def geometry(client, entity):
    features = await call(client, "nx_list_features")
    require(features["status"] == "success" and features["objects"]
            and all(row["kind"] == "feature" and row["part_id"] == entity["part_id"]
                    for row in features["objects"]), "wrong features or work part")
    health = await call(client, "nx_feature_health")
    require(health["status"] == "success" and len(health["objects"]) == len(features["objects"])
            and health["error_count"] in (None, 0), "unexpected feature health")
    for key, count in (("faces", 11), ("edges", 26)):
        report = await call(client, "nx_list_" + key, body_id=entity["id"])
        require(report["body_id"] == entity["id"] and report["partial"] is False
                and report["count"] == len(report[key]) == count, "wrong " + key)
    # A read-only work part is not a confirmed modeling target.
    await denied(client, "nx_box", l=10, w=10, h=2)
    return dict(features=len(features["objects"]), feature_errors=health["error_count"],
                faces=11, edges=26)


async def pending_only(client, state, expected):
    # Called only after all listeners have exited. BOOT checked this child's
    # Path.home() against the new scratch directory before importing any tools.
    ticket = state.parent / "pending-task.json"
    require(not state.exists() and not ticket.exists(), "unexpected listener or pending task")
    key = (await call(client, "nx_create_sketch"))["sketch_id"]
    await call(client, "nx_sketch_rectangle", sketch_id=key,
               corner1={"x": 0, "y": 0}, corner2={"x": 20, "y": 10})
    frozen = await call(client, "nx_finish_sketch", sketch_id=key)
    require(frozen["finished"] is True and frozen["model_modified"] is False, "bad local draft")
    await denied(client, "nx_extrude", sketch_id=key, distance=5)
    await denied(client, "nx_save_part")
    await call(client, "discard_draft", sketch_id=key)
    require(not ticket.exists(), "unbound command staged a task")
    pending = await call(client, "nx_create_part", path="trial.prt")
    require(pending["state"] == "pending_manual_review" and pending["model_modified"] is False
            and pending["operation"] == "new", "file was not held for review")
    raw = ticket.read_bytes()
    payload = json.loads(raw)
    require(payload["id"] == pending["task_id"] and payload["installation_id"] == expected
            and payload["track_file"] is True and payload["job"] == dict(op="new", path="trial.prt"),
            "task does not match the private test request")
    await denied(client, "nx_box", l=10, w=10, h=2)
    status = await call(client, "nx_task_status", task_id=pending["task_id"])
    require(status["task_id"] == pending["task_id"] and status["state"] == "pending_manual_review"
            and ticket.read_bytes() == raw and not (state.parent / "test-parts/trial.prt").exists(),
            "staged file task was consumed or changed")


async def menu(client, connected, integrated=False):
    from migration_schema import compare

    result = await client.list_tools()
    expected = expected_names(connected, integrated)
    names = [tool.name for tool in result.tools]
    require(not result.nextCursor and sorted(names) == sorted(expected), "unexpected live menu")
    if connected or integrated:
        from verify_workbuddy import schema

        entries = json.loads((HERE.parents[1] / "docs/tools.json").read_text(encoding="utf8"))
        schemas = {item["name"]: item["inputSchema"] for item in entries if item["name"] in expected}
        if integrated:
            schemas["nx_task_status"] = schema(["task_id"])
            schemas["discard_draft"] = schema(["sketch_id"])
        for tool in result.tools:
            if tool.name not in BASE:
                require(compare(schemas[tool.name], tool.inputSchema)["equal"],
                        "incompatible input for " + tool.name)
    for name in ("nx_status", "nx_toolbox"):
        info = await call(client, name)
        require(info["connected"] is connected, name + " disagrees with menu")
        if connected:
            require(info["work_part"] is True, "missing private work part")
        if name == "nx_toolbox":
            require(sorted(info["visible"]) == sorted(expected), "toolbox disagrees with list")


async def offline(client, reference, integrated=False):
    await menu(client, False, integrated)
    if integrated:
        await denied(client, "nx_list_features")
        for name in ("nx_list_faces", "nx_list_edges"):
            await denied(client, name, body_id=reference)
        await denied(client, "nx_box", l=10, w=10, h=2)
    for name in sorted(LIVE):
        args = {"body_id": reference} if name == "nx_check_body" else {}
        require((await client.call_tool(name, args)).isError, "offline tool available: " + name)


def near(actual, expected):
    return type(actual) in (int, float) and math.isclose(actual, expected, rel_tol=0, abs_tol=0.001)


async def inspect(client, integrated=False, licensed=False):
    await menu(client, True, integrated)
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
    details = await geometry(client, entity) if integrated else None
    if integrated and licensed:
        ranked = await call(client, "nx_edges", body=ref)
        lengths = [row["length"] for row in ranked["edges"]]
        require(len(lengths) == 26 and lengths == sorted(lengths, reverse=True)
                and min(lengths) > 0 and near(lengths[0],20), "unexpected measured edges")
        details["longest_mm"] = lengths[0]
        checked = ["nx_capabilities", "nx_tree", "nx_list_sketches", "nx_list_attributes",
                   "nx_list_drawing_sheets", "nx_list_dimensions", "nx_list_annotations", "nx_list_drafting_views"]
        for name in checked:
            info = await call(client, name)
            if name == "nx_list_drafting_views":
                require(info["no_active_sheet"] and info["snapshot"] is None
                        and info["views"] == [], "unexpected active sheet")
        details["extra_reads"] = checked
    reply = await call(client, "nx_release")
    require(reply["status"] == "success" and reply["release_requested"] is True
            and reply["model_modified"] is False, "release not acknowledged")
    return ref, {k: data[k] for k in ("volume_mm3", "area_mm2", "face_count", "edge_count")}, details


@asynccontextmanager
async def simulated(state, expected):
    import channel
    import nxak2_journal

    part = SimpleNamespace(Tag=10, Bodies=[SimpleNamespace(Tag=11, Name="bracket")])
    part.Features = [SimpleNamespace(Tag=12, Name="base", Suppressed=False,
                                     GetFeatureErrorMessages=list, GetFeatureWarningMessages=list)]
    session = SimpleNamespace(Parts=SimpleNamespace(Work=part))

    def dispatch(method):
        if method == "nx_list_faces:11":
            rows = [dict(index=i, tag=str(100 + i), type="Planar", color=1, edges=4)
                    for i in range(11)]
            return dict(body_id="11", faces=rows, partial=False, snapshot="a" * 64)
        if method == "nx_list_edges:11":
            rows = [dict(index=i, tag=str(200 + i), vertices_mm=[[i, 0, 0], [i, 1, 0]])
                    for i in range(26)]
            return dict(body_id="11", edges=rows, partial=False, snapshot="a" * 64)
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
    for name in ("channel", "engineering", "nxak2_journal", "solid_journal", "solid_ops", "workshop", "production"):
        capture._copy(v2 / (name + ".py"), folder / (name + ".py"))
    capture._copy(v2.parent / "tools/preview2/measure_journal.py", folder / "measure_journal.py")
    journal = folder / "listener.py"
    journal.write_text(JOURNAL, encoding="ascii")
    profile = folder / "NXProfile"
    profile.mkdir()
    # 2612 requires the Windows profile for licensing. JOURNAL pins Path.home()
    # to the private folder for the channel, and the MCP clients use a private home.
    env = capture.nx_process.environment(root, folder)
    env.update(NXAK_LOAD_ENUM=files.load_enum(root), NXAK_PRT_HASH=FIXTURE,
               NXAK_EXPECTED_INSTALL=expected, UGII_USER_PROFILE_DIR=str(profile))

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


async def lifecycle(client, state, expected, integrated=False):
    # Keep body tags identical so refusing old references depends on the binding.
    async with simulated(state, expected) as (session, stop):
        if integrated:
            current = session.Parts.Work
            session.Parts.Work = None
            expected_empty = expected_names(False, True) | {"nx_release"}
            page = await client.list_tools()
            require(not page.nextCursor and sorted(t.name for t in page.tools) == sorted(expected_empty),
                    "wrong empty-session menu")
            toolbox = await call(client, "nx_toolbox")
            require(toolbox["connected"] is True and toolbox["work_part"] is False
                    and sorted(toolbox["visible"]) == sorted(expected_empty), "expected no work part")
            await denied(client, "nx_list_bodies")
            await denied(client, "nx_list_features")
            for name, arguments in (
                ("nx_box", dict(l=10, w=10, h=2)), ("nx_sphere", dict(d=5)),
                ("nx_cylinder", dict(d=6, h=10)), ("nx_cone", dict(d1=10, d2=4, h=6)),
                ("nx_tube", dict(od=12, id=6, h=10)),
                ("nx_shaft", dict(segments=[{"d": 10, "len": 20}, {"d": 20, "len": 30}])),
            ):
                await denied(client, name, **arguments)
            require(not (state.parent / "pending-task.json").exists(), "shape staged with no work part")
            session.Parts.Work = current
        await menu(client, True, integrated)
        ref = (await call(client, "nx_list_bodies"))["objects"][0]["id"]
        session.Parts.Work = SimpleNamespace(Tag=20, Bodies=session.Parts.Work.Bodies)
        require((await client.call_tool("nx_check_body", {"body_id": ref})).isError,
                "reference survived a work part switch")
        await menu(client, True, integrated)
        require((await client.call_tool("nx_check_body", {"body_id": ref})).isError,
                "reference recovered after refresh")
        session.Parts.Work = SimpleNamespace(Tag=10, Bodies=session.Parts.Work.Bodies)
        await menu(client, True, integrated)
        await call(client, "nx_list_bodies")
        stop.set()
    # No intervening tools/list. The previous session must not release its successor.
    async with simulated(state, expected):
        require((await client.call_tool("nx_release", {})).isError,
                "stale release accepted on a replacement listener")
        await menu(client, True, integrated)
        await call(client, "nx_release")
    require(not state.exists(), "replacement listener was not released")


async def exercise(package, root, part, folder, integrated=False):
    v2 = (package / "v2").resolve(strict=True)
    sys.path.insert(0, str(v2))
    from engineering import installation_id

    expected = installation_id(root)
    state = folder / ".nxak-v2" / "live-default.json"
    state.parent.mkdir(mode=0o700)
    args = ["-I", "-B", "-c", BOOT, str(v2 / "workbuddy_runtime.py"), "--root", str(root), "--live"]
    if integrated:
        args.extend(["--inspect", "--model"])
    home = dict.fromkeys(("HOME", "USERPROFILE", "TEMP", "TMP", "APPDATA", "LOCALAPPDATA"),
                         str(folder))
    home.update(HOMEDRIVE=folder.drive, HOMEPATH=str(folder)[len(folder.drive):])
    params = StdioServerParameters(command=sys.executable, args=args, cwd=folder, env=home)
    async with stdio_client(params) as streams, ClientSession(*streams) as client:
        async with asyncio.timeout(30):
            await client.initialize()
            await offline(client, "missing", integrated)
        listener = simulated(state, expected) if part is None else licensed(state, expected, v2, root, part)
        async with listener:
            async with asyncio.timeout(25):
                ref, measured, details = await inspect(client, integrated, part is not None)
        require(not state.exists(), "listener still published after release")
        async with asyncio.timeout(10):
            await offline(client, ref, integrated)
        if part is None:
            async with asyncio.timeout(20):
                await lifecycle(client, state, expected, integrated)
        if integrated:
            async with asyncio.timeout(10):
                await pending_only(client, state, expected)
    base = expected_names(False, integrated)
    online = expected_names(True, integrated)
    extra = dict(integrated=True, inspection=details, file_pending_review=True,
                 unbound_model_rejected=True, simulated_empty_work_part=part is None) if integrated else {}
    return dict(simulated_restart_and_switch=part is None, scope="simulation" if part is None else "isolated_background_journal",
                menu_counts=[len(base), len(online), len(base)], inputs_verified=sorted(online - BASE),
                measured=measured, volume_mismatch_detected=True, released=True,
                post_release_rejected=True, foreground_verified=False, nx_verified=part is not None, **extra)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(allow_abbrev=False)
    for key in ("package", "root"):
        parser.add_argument("--" + key, type=Path, required=True)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--part", type=Path)
    mode.add_argument("--simulate", action="store_true")
    parser.add_argument("--integrated", action="store_true", help="also verify --inspect and --model")
    opts = parser.parse_args()
    with TemporaryDirectory(prefix="nxak-wb-live-") as temp:
        result = asyncio.run(exercise(opts.package, opts.root.resolve(strict=True),
                                      opts.part, Path(temp).resolve(), opts.integrated))
    print(json.dumps(result, allow_nan=False))
