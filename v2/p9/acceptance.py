import argparse
import asyncio
import json
import math
import os
from pathlib import Path
import time
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from p9.client import Writer, profile_config

BOX = dict(shape="box", l=40, w=30, h=20)
SHAPES = [BOX, dict(shape="shaft"), dict(shape="flange")]
LIMIT_PAIR = [dict(shape="box", l=100, w=100, h=100), dict(shape="flange")]


async def verify(root, profile, repeats=10, *, release=True):
    env = {"USERPROFILE": os.environ["USERPROFILE"]}
    entry = profile_config(root, profile)["mcpServers"]["nxak_p9"]
    params = StdioServerParameters(**entry, env=env)
    async with stdio_client(params) as streams, ClientSession(*streams) as c:
        await c.initialize()

        async def call(name, **kw):
            reply = await c.call_tool("p9_"+name, kw)
            if reply.isError:
                raise RuntimeError(reply.content)
            return reply.structuredContent

        async def send(mode, steps, expected):
            r = await call("status")
            key = r["request_id"]
            print("submit",r["seq"],key,mode,len(steps),flush=True)
            await call("submit", request_id=key, seq=r["seq"], steps=steps, mode=mode)
            for _ in range(200):
                receipt = await call("receipt", request_id=key)
                if receipt["state"]!="unconfirmed":
                    break
                await asyncio.sleep(.1)
            assert await call("recover",seq=r["seq"]) == receipt
            print(json.dumps(receipt),flush=True)
            assert receipt["state"]==expected and len(receipt["steps"])==len(steps)
            right = None
            for row, step in zip(receipt["steps"],steps):
                bounds = row["bounds_mm"]
                if right is not None:
                    assert bounds[0] - right >= 20 - .001
                right = bounds[3]
                if step["shape"] == "box":
                    target = step["l"] * step["w"] * step["h"]
                else:
                    target = {"shaft":1720*math.pi,"flange":13110*math.pi}[step["shape"]]
                assert row["shape"]==step["shape"] and math.isclose(row["volume_mm3"],target,rel_tol=.001)
            return receipt

        initial=await call("status")
        assert initial["seq"]==0 and initial["bodies"]==0 and initial["remaining"]==150
        for group in [[BOX], SHAPES, LIMIT_PAIR]:
            assert (await send("keep",group,"completed"))["bodies"]==len(group)
            assert (await send("undo",[],"undone"))["bodies"]==0
        for _ in range(repeats):
            assert (await send("preview",[BOX]*10,"rolled_back_preview"))["bodies"]==0

        final = await call("status")
        assert final["bodies"] == 0 and final["seq"] == 6 + repeats and not final["locked"]
        print("final", final, flush=True)
        if release:
            print("released",await call("release"),flush=True)


def observe_expiry(writer, expected_seq=16):
    """Observe a completed acceptance batch without sending additional writes."""
    endpoint = writer.folder.parent / ("live-" + writer.profile + ".json")
    started = endpoint.stat().st_ctime
    initial_age = time.time() - started
    if not 0 <= initial_age < 895:
        raise RuntimeError("Cannot establish pre-expiry baseline")
    baseline = writer.status()
    last_seen = None
    elapsed = time.monotonic()
    while endpoint.exists():
        age = initial_age + time.monotonic() - elapsed
        if age > 925:
            raise RuntimeError("Grant exceeded expected lifetime")
        if age < 896:
            status = writer.status()
            if (status["session_pid"] != baseline["session_pid"]
                    or status["work_part_tag"] != baseline["work_part_tag"]
                    or status["bodies"] or status["locked"] or status["seq"] != expected_seq):
                raise RuntimeError("Session changed during expiry observation")
            last_seen = age
            time.sleep(max(.2, min(45, 895 - age)))
        else:
            time.sleep(.2)
    observed = initial_age + time.monotonic() - elapsed
    if last_seen is None or last_seen < 890 or not 898 <= observed <= 925:
        raise RuntimeError("Observed grant loss outside the expiry window")
    try:
        writer.status()
    except (OSError, ValueError):
        pass
    else:
        raise RuntimeError("Expired writer still reachable")
    if writer.recover(expected_seq - 1)["state"] != "rolled_back_preview":
        raise RuntimeError("Missing final preview receipt")
    return {"last_active_seconds": round(last_seen, 2), "removed_seconds": round(observed, 2)}


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Run without optimization")
    parser = argparse.ArgumentParser(description="Run the P9 test-part modeling and undo suite")
    parser.add_argument("profile")
    parser.add_argument("--wait-expiry", action="store_true",
                        help="observe natural expiry instead of revoking the test grant")
    args = parser.parse_args()
    root = Path(os.environ["UGII_BASE_DIR"])
    asyncio.run(verify(root, args.profile, release=not args.wait_expiry))
    if args.wait_expiry:
        print(json.dumps(observe_expiry(Writer(root, args.profile))))
