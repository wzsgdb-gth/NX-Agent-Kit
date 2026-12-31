"""Compare default and --v1-results real stdio replies on one private listener.

Use --simulate without NX or --part with the fixed 07.37 U-bracket. No writes,
client settings, existing queues or foreground NX processes are involved.
"""
import argparse
import asyncio
from contextlib import asynccontextmanager
import json
import math
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

sys.path.insert(0, str(Path(__file__).resolve().parent))
import verify_workbuddy_live as live
from verify_workbuddy_live import BOOT, call, denied, require, near

LISTS = {"nx_list_features": "feature", "nx_list_sketches": "sketch", "nx_list_bodies": "body"}
OPERATIONS = {"nx_list_drawing_sheets": "objects", "nx_list_drafting_views": "views",
              "nx_list_dimensions": "dimensions", "nx_list_annotations": "notes"}
DISTANCE = "nx_measure_distance"
FIELDS = {"id", "kind", "name", "part_id"}


@asynccontextmanager
async def simulated(state, expected):
    import nxak2_journal
    original = nxak2_journal.inspect_session

    def dispatch(session, method):
        if method == 'query:{"op":"edges","a":"11","indices":[0,1]}':
            return dict(distance_mm=5.0, point1_mm=[0, 0, 0], point2_mm=[0, 0, 5])
        for name, field in OPERATIONS.items():
            if name == method and field != "objects":
                return {field: [{"id": "31", "name": "A\u03a9"}], "partial": False}
        return original(session, method)

    with patch.object(nxak2_journal, "inspect_session", dispatch):
        async with live.simulated(state, expected) as (session, stop):
            part = session.Parts.Work
            part.Sketches = [SimpleNamespace(Tag=21, Name="profile")]
            part.DrawingSheets = [SimpleNamespace(Tag=22, Name="A4")]
            part.Features[0].FeatureType = "BLOCK"
            yield part


@asynccontextmanager
async def connect(v2, root, folder, legacy):
    args = ["-I", "-B", "-c", BOOT, str(v2 / "workbuddy_runtime.py"), "--root", str(root),
            "--live", "--inspect", "--queries"]
    if legacy:
        args.append("--v1-results")
    home = dict.fromkeys(("HOME", "USERPROFILE", "TEMP", "TMP", "APPDATA", "LOCALAPPDATA"),
                         str(folder))
    home.update(HOMEDRIVE=folder.drive, HOMEPATH=str(folder)[len(folder.drive):])
    params = StdioServerParameters(command=sys.executable, args=args, cwd=folder, env=home)
    async with stdio_client(params) as streams, ClientSession(*streams) as client:
        await client.initialize()
        yield client


async def projected(client, name, **args):
    result = await client.call_tool(name, args)
    require(not result.isError and isinstance(result.structuredContent, dict)
            and len(result.content) == 1 and result.content[0].type == "text"
            and json.loads(result.content[0].text) == result.structuredContent,
            "structured and text result disagree: " + name)
    return result.structuredContent


async def menus(default, legacy, connected):
    async def read(client):
        page = await client.list_tools()
        names = {t.name: t.inputSchema for t in page.tools}
        require(not page.nextCursor and len(page.tools) == len(names), "invalid tool page")
        if connected and client is legacy:
            for t in page.tools:
                if t.name in LISTS or t.name in OPERATIONS or t.name == DISTANCE:
                    expected = {"status", "message"} | ({"objects"} if t.name in LISTS else set())
                    require(t.outputSchema and set(t.outputSchema["properties"]) == expected
                            and t.outputSchema.get("additionalProperties") is False,
                            "wrong V1 output schema: " + t.name)
        return names

    a, b = await read(default), await read(legacy)
    required = set(LISTS) | set(OPERATIONS) | {DISTANCE, "nx_release", "nx_check_body"}
    if connected:
        for hidden in ("nx_min_distance", "nx_interference"):
            require(hidden in a and hidden not in b, "numeric-only tool visible in V1 mode")
            del a[hidden]
            await denied(legacy, hidden, tag1=1, tag2=2)
    require(a == b and (required <= a.keys() if connected else required.isdisjoint(a)),
            "result mode changed menu or input declarations")


async def compare(default, legacy, part):
    await menus(default, legacy, True)
    for name, kind in LISTS.items():
        a, b = await call(default, name), await projected(legacy, name)
        require(set(b) == {"status", "objects", "message"} and a["status"] == b["status"] == "success"
                and a["message"] == b["message"], "ObjectListResult envelope " + name)
        if kind == "feature":
            require(a["objects"] and "feature_type" in a["objects"][0] and not a["partial"],
                    "default mode lost feature metadata")
        for source, row in zip(a["objects"], b["objects"], strict=True):
            require(set(row) == FIELDS and row["kind"] == kind and all(type(v) is str for v in row.values()),
                    "ObjectListResult fields " + name)
            require(all(row[k] == source[k] for k in FIELDS if k != "id" or kind != "body"),
                    "object values " + name)
        if kind == "body":
            first, = a["objects"]
            second, = b["objects"]
            ref, old = first["id"], second["id"]
            require(ref != old and all(r.startswith("body_") for r in (ref, old)), "opaque references")
    await denied(legacy, "nx_check_body", body_id=ref)
    await denied(default, "nx_check_body", body_id=old)
    check = await call(legacy, "nx_check_body", body_id=old, expected_volume=live.VOLUME)
    require(check["volume_matches"] and near(check["volume_mm3"], live.VOLUME)
            and near(check["area_mm2"], live.AREA), "measurement changed")
    for name, field in OPERATIONS.items():
        a, b = await call(default, name), await projected(legacy, name)
        prefix = a["message"] + "\n" if a["message"] else ""
        message = prefix + json.dumps({field: a[field]}, ensure_ascii=False, separators=(",", ":"),
                                      allow_nan=False)
        require(a["status"] == "success" and a["partial"] is False and
                b == dict(status="success", message=message), "OperationResult " + name)
    # GetEdges order varies by release. Match the same two physical fixture edges.
    pair = (0, 1)
    if part is None:
        async def fixture_edges(client, body):
            result = await call(client, "nx_list_edges", body_id=body)
            require(not result["partial"] and result["count"] == 26, "incomplete U-bracket")
            planes = {0: {}, 5: {}}
            for row in result["edges"]:
                vertices = row["vertices_mm"]
                if len(vertices) != 2:
                    continue
                xy = tuple(sorted((round(x, 5), round(y, 5)) for x, y, z in vertices))
                if xy[0] == xy[1]:
                    continue
                for plane in planes:
                    if all(near(v[2], plane) for v in vertices):
                        require(xy not in planes[plane], "ambiguous fixture edge")
                        planes[plane][xy] = row["index"]
            key = min(planes[0].keys() & planes[5].keys())
            return key, tuple(planes[z][key] for z in (0, 5))
        key, pair = await fixture_edges(default, ref)
        require((key, pair) == await fixture_edges(legacy, old), "different edge mapping")
    args = dict(edge_index_1=pair[0], edge_index_2=pair[1])
    a = await call(default, DISTANCE, body_id=ref, **args)
    b = await projected(legacy, DISTANCE, body_id=old, **args)
    require(a["status"] == "success" and math.isfinite(a["distance_mm"]) and a["distance_mm"] >= 0
            and b == dict(status="success", message=a["message"]), "distance result")
    require(near(a["distance_mm"], 5), "wrong fixture distance")
    if part is not None:
        part.Features = [SimpleNamespace(Tag=100+i, Name="f") for i in range(51)]
        require((await call(default, "nx_list_features"))["partial"] is True, "expected partial list")
        await denied(legacy, "nx_list_features")
    again, = (await call(legacy, "nx_list_bodies"))["objects"]
    require(again["id"] != old, "old body id reused")
    await denied(legacy, "nx_check_body", body_id=old)
    release = await call(legacy, "nx_release")
    require(release["release_requested"] is True and release["model_modified"] is False, "release failed")
    return a["distance_mm"]


async def run(opts, folder):
    v2 = (opts.package / "v2").resolve(strict=True)
    sys.path.insert(0, str(v2))
    from engineering import installation_id

    root = opts.root.resolve(strict=True)
    expected = installation_id(root)
    state = folder / ".nxak-v2/live-default.json"
    state.parent.mkdir(mode=0o700)
    async with connect(v2, root, folder, False) as default, connect(v2, root, folder, True) as legacy:
        await menus(default, legacy, False)
        await denied(legacy, "nx_list_bodies")
        listener = simulated(state, expected) if opts.simulate else live.licensed(
            state, expected, v2, root, opts.part.resolve(strict=True))
        async with listener as part:
            async with asyncio.timeout(25):
                distance = await compare(default, legacy, part if opts.simulate else None)
        require(not state.exists() and not (state.parent / "pending-task.json").exists(), "leaked state")
        await menus(default, legacy, False)
        await denied(legacy, "nx_list_features")
    return dict(nx_verified=not opts.simulate, foreground_verified=False, inputs_unchanged=True,
                object_results=sorted(LISTS), operation_results=sorted([*OPERATIONS, DISTANCE]),
                partial_rejected_simulated=opts.simulate, distance_mm=distance,
                cross_client_rejected=True, stale_rejected=True, released=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(allow_abbrev=False)
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--package", type=Path, required=True)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--simulate", action="store_true")
    mode.add_argument("--part", type=Path)
    opts = parser.parse_args()
    with TemporaryDirectory(prefix="nxak-results-") as temp:
        print(json.dumps(asyncio.run(run(opts, Path(temp).resolve())), allow_nan=False))
