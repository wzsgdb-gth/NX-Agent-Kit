"""Exercise the runtime and adaptation read-only roles on a single new journal."""

import argparse
import asyncio
import sys
import time
from contextlib import asynccontextmanager
from pathlib import Path

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from channel import state_path
from engineering import installation_id


@asynccontextmanager
async def adaptation(root, errlog=sys.stderr):
    server = StdioServerParameters(
        command=sys.executable,
        args=[str(Path(__file__).with_name("serve.py")), "adapt", "--root", str(root)],
    )
    async with (
        stdio_client(server, errlog=errlog) as streams,
        ClientSession(*streams) as client,
    ):
        await client.initialize()
        yield client


async def _read(client, name):
    reply = await client.call_tool(name, {})
    if reply.isError or not isinstance(reply.structuredContent, dict):
        raise RuntimeError(name + " 未返回有效会话信息")
    return reply.structuredContent


def _identity(path):
    info = path.stat()
    return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns


async def _ended(path, timeout=3):
    deadline = time.monotonic() + timeout
    while True:
        try:
            path.lstat()
        except FileNotFoundError:
            return
        if time.monotonic() >= deadline:
            raise TimeoutError("只读会话文件尚未清理")
        await asyncio.sleep(0.05)


async def check(client, path, wait=90, *, adapt_client=None, expected=None):
    """Standalone runtime smoke tests may omit adapt. Acceptance B requires both."""
    tools = {tool.name for tool in (await client.list_tools()).tools}
    if tools != {"nx_status", "nx_part_info"}:
        raise RuntimeError("运行时工具清单与预期不一致")
    if adapt_client is not None:
        tools = {tool.name for tool in (await adapt_client.list_tools()).tools}
        if tools != {"dev_discover_nx", "nx_live_capabilities"} or not expected:
            raise RuntimeError("适配工具清单或安装选择无效")
    elif expected is not None:
        raise RuntimeError("缺少适配工具")
    if path.exists():
        raise RuntimeError("已有会话记录，请先确认并结束原来的 Journal")
    print(f"请在 {wait} 秒内用 NX 播放 nxak2_journal.py", flush=True)
    deadline = time.monotonic() + wait
    while not (path.exists() and path.stat().st_size):
        if time.monotonic() >= deadline:
            raise TimeoutError("没有检测到新会话，请核对用户目录和 Journal 启动结果")
        await asyncio.sleep(0.1)

    identity = _identity(path)
    status = await _read(client, "nx_status")
    work = status.get("work_part")
    if status.get("connected") is not True or type(work) is not bool:
        raise RuntimeError("nx_status 未返回有效会话信息")
    result = {"status": "no_work_part"}
    if adapt_client is not None:
        if _identity(path) != identity:
            raise RuntimeError("只读会话已变更")
        report = await _read(adapt_client, "nx_live_capabilities")
        live = report.get("live")
        if (
            report.get("session_matches_selection") is not True
            or not isinstance(live, dict)
            or live.get("installation_id") != expected
            or live.get("work_part") is not work
            or not isinstance(live.get("members_present"), dict)
            or not live["members_present"]
            or any(
                value is not None and type(value) is not bool
                for value in live["members_present"].values()
            )
            or live.get("execution_verified") is not False
        ):
            raise RuntimeError("实时能力或安装匹配检查失败")
        result["session_matches_selection"] = True
        result["members_checked"] = len(live["members_present"])
    if _identity(path) != identity:
        raise RuntimeError("只读会话已变更")
    # A successful nx_part_info ends channel.host. Never delete its file here.
    data = await _read(client, "nx_part_info")
    if data.get("connected") is not True or data.get("work_part") is not work:
        raise RuntimeError("工作件状态不一致")
    if work:
        for field in ("body_count", "feature_count"):
            if type(data.get(field)) is not int or data[field] < 0:
                raise RuntimeError("零件统计无效")
            result[field] = data[field]
        result["status"] = "review"
        print("几何体数量", data["body_count"], "特征数量", data["feature_count"])
    await _ended(path)
    result["session_file_removed"] = True
    return result


async def main():
    from adapt import discover

    parser = argparse.ArgumentParser()
    parser.add_argument("--root", type=Path)
    roots = discover(parser.parse_args().root)
    if len(roots) != 1:
        parser.error("请用 --root 选择一个有效的 NX 安装目录")
    root = roots[0]
    server = StdioServerParameters(
        command=sys.executable,
        args=[str(Path(__file__).with_name("serve.py")), "runtime", "--root", str(root)],
    )
    async with (
        stdio_client(server) as streams,
        ClientSession(*streams) as client,
        adaptation(root) as adapter,
    ):
        await client.initialize()
        result = await check(
            client, state_path("default"),
            adapt_client=adapter, expected=installation_id(root),
        )
        print("已核对安装并确认会话文件清理", result["status"])


if __name__ == "__main__":
    asyncio.run(main())
