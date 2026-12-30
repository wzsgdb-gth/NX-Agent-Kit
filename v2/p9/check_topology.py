"""Explicit acceptance run. Creates two new local plate jobs and inspects copies."""
import argparse
import asyncio
import math
import os
from pathlib import Path
import sys

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client


async def check(root, flange_task):
    launcher = Path(__file__).resolve().parents[1] / "serve.py"
    env = {key: os.environ[key] for key in (
        "USERPROFILE", "SPLM_LICENSE_SERVER", "UGII_LANG", "TMP", "PROGRAMDATA", "UGII_BASE_DIR"
    ) if key in os.environ}
    params = StdioServerParameters(command=sys.executable, args=[
        str(launcher), "background", "--root", str(root)
    ], env=env)
    async with stdio_client(params) as streams, ClientSession(*streams) as client:
        await client.initialize()

        async def call(name, **kw):
            response = await client.call_tool("nx_background_" + name, kw)
            if response.isError:
                raise RuntimeError(response.content)
            return response.structuredContent

        top = await call("inspect", task_id=flange_task, diameter_mm=8, expected_count=4)
        bottom = await call("inspect", task_id=flange_task, diameter_mm=8,
                            expected_count=4, side="bottom")
        assert top["fingerprint"] == bottom["fingerprint"]
        assert (top["faces"], top["edges"], top["cylinders"]) == (8, 12, 6)
        assert math.isclose(top["volume_mm3"], 13110 * math.pi, rel_tol=.001)
        for report, z in ((top, 10), (bottom, 0)):
            assert [item["center_mm"] for item in report["rims"]] == [
                [-30, 0, z], [0, -30, z], [0, 30, z], [30, 0, z]]
        assert top["bore_counts"] == {"through": 5}
        cap = await call("select", task_id=flange_task, expected_fingerprint=top["fingerprint"],
                         intent={"kind": "end_plane", "side": "top"})
        assert abs(cap["end_plane"]["z_mm"] - 10) < .001
        assert len(cap["end_plane"]["edge_ids"]) == 6
        print("flange top and bottom passed", flush=True)
        try:
            await call("inspect", task_id=flange_task, diameter_mm=8, expected_count=3)
        except RuntimeError as exc:
            if "resolved 4" not in str(exc):
                raise
        else:
            raise AssertionError("Wrong expected count accepted")
        print("ambiguous count rejected", flush=True)
        plates = []
        for x in (20, 25):
            job = await call("submit", shape="plate", params=dict(
                l=100, w=60, h=20, holes=[[x, 30, 8], [80, 30, 8]]))
            key = job["task_id"]
            print("submitted plate", key, flush=True)
            for _ in range(240):
                state = (await call("status", task_id=key))["state"]
                if state not in ("queued", "running"):
                    break
                await asyncio.sleep(.5)
            if state != "completed":
                raise RuntimeError("Inspect original plate job. Never replay automatically")
            plate = await call("inspect", task_id=key, diameter_mm=8, expected_count=2)
            assert [row["center_mm"] for row in plate["rims"]] == [[x, 30, 20], [80, 30, 20]]
            print("plate", x, plate["bounds_mm"], plate["volume_mm3"], plate["fingerprint"], flush=True)
            plates.append(plate)
        a, b = plates
        assert math.isclose(a["volume_mm3"], b["volume_mm3"], abs_tol=1e-6)
        assert all(abs(x-y) < .001 for x, y in zip(a["bounds_mm"], b["bounds_mm"]))
        assert (a["faces"], a["edges"]) == (b["faces"], b["edges"])
        assert a["fingerprint"] != b["fingerprint"]
        print("moved hole detected", flush=True)
        delta = await call("compare_holes", before_id=a["task_id"], after_id=b["task_id"],
                           diameter_mm=8, expected_count=2)
        assert delta["fingerprint_changed"] and not delta["bounds_changed"]
        assert delta["removed_centers_mm"] == [[20, 30, 20]]
        assert delta["added_centers_mm"] == [[25, 30, 20]]
        assert delta["unchanged_centers"] == 1
        try:
            await call("select", task_id=b["task_id"], expected_fingerprint=a["fingerprint"],
                       intent={"kind": "end_plane", "side": "top"})
        except RuntimeError as exc:
            if "fingerprint mismatch" not in str(exc):
                raise
        else:
            raise AssertionError("Stale fingerprint accepted")
        print("position comparison and stale selection checks passed", flush=True)


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Run without optimization")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--flange-task", required=True)
    parser.add_argument("--create-two-plates", action="store_true", required=True)
    args = parser.parse_args()
    asyncio.run(check(Path(os.environ["UGII_BASE_DIR"]), args.flange_task))
