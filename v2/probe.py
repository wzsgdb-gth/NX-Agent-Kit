"""Run a read-only MCP smoke test against one manually started NX journal."""

import asyncio
import sys
import time
from pathlib import Path

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from channel import state_path


async def check(client, path, wait=90):
    tools = {tool.name for tool in (await client.list_tools()).tools}
    if tools != {"nx_status", "nx_part_info"}:
        raise RuntimeError("运行时工具清单与预期不一致")
    if path.exists():
        raise RuntimeError("已有会话记录，请先确认并结束原来的 Journal")
    print(f"请在 {wait} 秒内用 NX 播放 nxak2_journal.py", flush=True)
    deadline = time.monotonic() + wait
    while not (path.exists() and path.stat().st_size):
        if time.monotonic() >= deadline:
            raise TimeoutError("没有检测到新会话，请核对用户目录和 Journal 启动结果")
        await asyncio.sleep(0.1)
    result = {"status": "no_work_part"}
    for name in ("nx_status", "nx_part_info"):
        reply = await client.call_tool(name, {})
        data = reply.structuredContent
        if (
            reply.isError
            or not data
            or data.get("connected") is not True
            or type(data.get("work_part")) is not bool
        ):
            raise RuntimeError(name + " 未返回有效会话信息")
        if name == "nx_part_info" and data["work_part"]:
            for field in ("body_count", "feature_count"):
                if type(data.get(field)) is not int or data[field] < 0:
                    raise RuntimeError("零件统计无效")
            result = {
                "status": "review",
                "body_count": data["body_count"],
                "feature_count": data["feature_count"],
            }
            print("几何体数量", data["body_count"], "特征数量", data["feature_count"])
        print(name, "通过" if data["work_part"] else "已连接，当前没有工作零件")
    return result


async def main():
    server = StdioServerParameters(
        command=sys.executable,
        args=[str(Path(__file__).with_name("serve.py")), "runtime"],
    )
    async with stdio_client(server) as streams, ClientSession(*streams) as client:
        await client.initialize()
        await check(client, state_path("default"))


if __name__ == "__main__":
    asyncio.run(main())
