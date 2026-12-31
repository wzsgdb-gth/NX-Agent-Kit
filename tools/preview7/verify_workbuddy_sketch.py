"""Offline stdio acceptance of the WorkBuddy sketch and file-session role.

Only local drafts are created. No file is opened, no task is approved, and
neither NX nor a GUI client is started. Run from a trusted developer checkout.
"""
import argparse
import asyncio
import json
import math
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from verify_workbuddy import call, check_menu, require, schema, session


V1_NAMES = {
    "nx_create_part", "nx_open_part", "nx_save_part", "nx_close_part", "nx_export_step",
    "nx_create_sketch", "nx_sketch_new", "nx_sketch_line", "nx_sketch_add_line",
    "nx_sketch_circle", "nx_sketch_add_circle", "nx_sketch_rectangle", "nx_sketch_arc",
    "nx_sketch_add_arc", "nx_sketch_status", "nx_sketch_solve", "nx_finish_sketch",
    "nx_sketch_close", "nx_extrude", "nx_revolve",
}


def point(x, y):
    return dict(x=x, y=y)


def summary(data, ref, lines, circles, *, finished=False):
    require(isinstance(ref, str) and ref and data["sketch_id"] == ref
            and data["lines"] == lines and data["circles"] == circles
            and data["finished"] is finished and data["model_modified"] is False,
            "unexpected draft state")


async def rejected(client, name, **args):
    reply = await client.call_tool(name, args)
    require(reply.isError, "unexpected acceptance of " + name)


async def discard(client, ref):
    result = await call(client, "discard_draft", sketch_id=ref)
    require(result["discarded"] is True, "failed to discard draft")
    await rejected(client, "nx_sketch_status", sketch=ref)


async def polygon(client):
    draft = await call(client, "nx_create_sketch")
    key = draft["sketch_id"]
    summary(draft, key, 0, 0)
    vertices = [point(0, 0), point(30, 0), point(30, 20), point(0, 20)]
    center = point(10, 10)
    await rejected(client, "nx_sketch_line", sketch_id=key, start=vertices[0],
                   end=dict(vertices[1], z=1))
    await rejected(client, "nx_sketch_add_line", sketch=key, x1=0, y1=0, x2=True, y2=1)
    for index, start in enumerate(vertices):
        end = vertices[(index + 1) % len(vertices)]
        if index % 2:
            data = await call(client, "nx_sketch_add_line", sketch=key, x1=start["x"],
                              y1=start["y"], x2=end["x"], y2=end["y"])
        else:
            data = await call(client, "nx_sketch_line", sketch_id=key, start=start, end=end)
        summary(data, key, index + 1, 0)
        if index == 1:
            await rejected(client, "nx_finish_sketch", sketch_id=key)
    await rejected(client, "nx_sketch_circle", sketch_id=key, center=center, diameter=0)
    await rejected(client, "nx_sketch_add_circle", sketch=key, cx=40, cy=10, radius=3)
    data = await call(client, "nx_sketch_circle", sketch_id=key, center=center, diameter=6)
    summary(data, key, 4, 1)
    solved = await call(client, "nx_sketch_solve", sketch=key)
    summary(solved, key, 4, 1)
    await rejected(client, "nx_extrude", sketch_id=key, distance=5)
    summary(await call(client, "nx_finish_sketch", sketch_id=key), key, 4, 1, finished=True)
    # Even a valid, frozen profile cannot create a task without a file receipt.
    await rejected(client, "nx_extrude", sketch_id=key, distance=5)
    await rejected(client, "nx_sketch_circle", sketch_id=key, center=point(20, 10), diameter=2)
    final = await call(client, "nx_sketch_status", sketch=key)
    summary(final, key, 4, 1, finished=True)
    require(final["vertices"] == vertices and final["circles_xy_d"] == [[center, 6]],
            "frozen geometry differs from the ordered line loop and hole")
    await discard(client, key)


async def rectangle(client):
    draft = await call(client, "nx_sketch_new")
    key = draft["sketch_id"]
    summary(draft, key, 0, 0)
    summary(await call(client, "nx_sketch_rectangle", sketch_id=key,
                       corner1=point(0, 0), corner2=point(40, 20)), key, 4, 0)
    await rejected(client, "nx_sketch_add_circle", cx=20, cy=10, radius=4)
    summary(await call(client, "nx_sketch_add_circle", sketch=key, cx=20, cy=10, radius=4),
            key, 4, 1)
    summary(await call(client, "nx_sketch_close", sketch=key), key, 4, 1, finished=True)
    final = await call(client, "nx_sketch_status", sketch=key)
    require(final["circles_xy_d"] == [[point(20, 10), 8]], "radius conversion changed")
    await discard(client, key)


async def arc(client, closure):
    key = (await call(client, "nx_create_sketch"))["sketch_id"]
    if closure == "chord":
        await call(client, "nx_sketch_arc", sketch_id=key, center=point(0, 0), radius=10)
    else:
        await call(client, "nx_sketch_add_arc", sketch=key, cx=0, cy=0, radius=10, end_deg=90)
    await rejected(client, "nx_finish_sketch", sketch_id=key)
    await rejected(client, "nx_sketch_line", sketch_id=key, start=point(0, 10), end=point(7, 7))
    start = point(0, 10)
    if closure == "sector":
        await call(client, "nx_sketch_line", sketch_id=key, start=start, end=point(0, 0))
        await rejected(client, "nx_finish_sketch", sketch_id=key)
        start = point(0, 0)
    await call(client, "nx_sketch_line", sketch_id=key, start=start, end=point(10, 0))
    final = await call(client, "nx_finish_sketch", sketch_id=key)
    area = 25 * math.pi - (50 if closure == "chord" else 0)
    require(final["finished"] is True and final["model_modified"] is False
            and final["arc"]["closure"] == closure and math.isclose(final["area_mm2"], area),
            "incorrect arc closure or area")
    await discard(client, key)


async def exercise(package, root, folder):
    v2 = (package / "v2").resolve(strict=True)
    sys.path.insert(0, str(v2))
    from core_migration import read_catalog

    catalog, digest = read_catalog(HERE.parents[1] / "docs/tools.json")
    expected = {name: catalog[name] for name in V1_NAMES}
    expected["discard_draft"] = schema(["sketch_id"])
    home = dict.fromkeys(("HOME", "USERPROFILE", "TEMP", "TMP", "APPDATA", "LOCALAPPDATA",
                          "UGII_USER_PROFILE_DIR"), str(folder))
    home.update(HOMEDRIVE=folder.drive, HOMEPATH=str(folder)[len(folder.drive):])
    async with asyncio.timeout(45):
        async with session(v2 / "workbuddy_sketch.py", folder, home, root) as client:
            await check_menu(client, expected)
            await polygon(client)
            await rectangle(client)
            await arc(client, 'chord')
            await arc(client, 'sector')
    require(not any(p.is_file() for p in folder.rglob("*")), "unexpected files after offline drafts")
    return dict(scope="offline_sketch_stdio", catalog_sha256=digest, v1_inputs_matched=len(V1_NAMES),
                extra_tools=["discard_draft"], frozen_drafts=4, discarded_drafts=4, invalid_rejected=True,
                unbound_extrude_rejected=True, nx_started=False, cutover_allowed=False)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(allow_abbrev=False)
    for name in ("package", "root"):
        parser.add_argument("--" + name, type=Path, required=True)
    args = parser.parse_args()
    with TemporaryDirectory(prefix="nxak-sketch-") as temp:
        result = asyncio.run(exercise(args.package, args.root.resolve(strict=True), Path(temp).resolve()))
    print(json.dumps(result, allow_nan=False))
