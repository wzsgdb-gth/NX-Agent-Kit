import asyncio
import json
import math
import os
from pathlib import Path
import sys
import time
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from p9.client import profile_config

BOX = dict(shape="box", l=40, w=30, h=20)
SHAPES = [BOX, dict(shape="shaft"), dict(shape="flange")]
LIMIT_PAIR = [dict(shape="box", l=100, w=100, h=100), dict(shape="flange")]


async def verify(root, profile, repeats=10):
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
        print("final",await call("status"),flush=True)
        print("released",await call("release"),flush=True)


if __name__=="__main__":
    if not __debug__:
        raise RuntimeError("Run without optimization")
    asyncio.run(verify(Path(os.environ["UGII_BASE_DIR"]),sys.argv[1]))
