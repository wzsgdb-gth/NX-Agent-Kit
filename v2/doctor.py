"""Diagnose the V2 profile and test only freshly generated stdio launch entries."""

import asyncio
import json
import os
import sys
from pathlib import Path

# Minimal sentinels for a generated profile. Handshakes must not invoke NX tools.
MENUS = {
    "runtime": {"nx_status", "nx_part_info"},
    "adapt": {"dev_discover_nx", "nx_live_capabilities"},
    "guide": {"dev_api_examples", "dev_api_errors"},
    "api": {"dev_api_index", "dev_api_search"},
    "model": {"prepare_test_box"},
    "sketch": {"nx_create_sketch", "nx_extrude"},
    "direct": {"nx_move_face", "nx_datum_plane"},
    "assembly": {"nx_tree", "nx_list_attributes"},
    "background": {"nx_background_submit", "nx_background_status"},
}


def plan(report, requirements):
    findings = []

    def add(code, action):
        findings.append({"code": code, "action": action})

    if report["mcp"] is None:
        add(
            "missing_mcp",
            "在外部虚拟环境运行 python -m pip install -r requirements.txt。",
        )
    if report["selection"] != "unique":
        add(
            report["selection"] + "_installation",
            "用 --root 指定一套含 NXBIN 或 UGII 的安装。",
        )
    else:
        install = report["installations"][0]
        if not install["xml"] and not install["hxx"]:
            add("no_docs", "未找到本机文档，先跳过 api 服务。")
        if not install["runner"]:
            add("no_runner", "缺少 run_journal.exe，保持后台服务关闭。")
    roles = {}
    live = report["live"]
    if live == "not_requested":
        add("offline", "需要实机检查时在测试件播放 nxak2_journal.py，再运行 --live。")
    elif live == "unavailable":
        add(
            "journal_unavailable", "确认只读 Journal 仍在监听，核对当前用户及 NX 会话。"
        )
    elif not report.get("session_matches_selection"):
        add("installation_mismatch", "停止写入，核对 UGII_BASE_DIR 和所选 NX 目录。")
    elif live.get("work_part") is not True:
        add("no_work_part", "打开毫米测试件，再检查 Python 成员。")
    else:
        members = live["members_present"]
        for role, names in requirements.items():
            missing = [name for name in names if members.get(name) is False]
            unknown = [
                name
                for name in names
                if members.get(name) is not True and members.get(name) is not False
            ]
            roles[role] = {
                "missing": missing,
                "unknown": unknown,
                "candidate": not (missing or unknown),
            }
        if any(not info["candidate"] for info in roles.values()):
            add(
                "binding_gaps",
                "仅选择候选服务。缺失成员需核对版本，未知成员需核对授权和本机 Python 绑定。",
            )
    return {"findings": findings, "roles": roles, "automatic_write_retry": False}


def unique_object(pairs):
    data = {}
    for key, value in pairs:
        if key in data:
            raise ValueError("duplicate key")
        data[key] = value
    return data


def audit(path, expected):
    """Compare without importing, executing or echoing any supplied entries."""
    try:
        if path.is_symlink() or not path.is_file() or path.stat().st_size > 1048576:
            raise ValueError("expected small local file")
        data = json.loads(
            path.read_text(encoding="utf-8-sig"), object_pairs_hook=unique_object
        )
        if not isinstance(data, dict) or not isinstance(data.get("mcpServers"), dict):
            raise TypeError("missing servers")
    except (OSError, ValueError, TypeError, RecursionError):
        return {
            "status": "unreadable_or_invalid",
            "action": "检查文件格式和路径，必要时生成独立的新配置。",
        }
    have = data["mcpServers"]
    want = expected["mcpServers"]
    missing = sorted(want.keys() - have.keys())
    changed = {}
    for name in sorted(want.keys() & have.keys()):
        entry = have[name]
        if not isinstance(entry, dict):
            changed[name] = ["invalid_entry"]
            continue
        diff = [k for k in ("command", "args") if entry.get(k) != want[name][k]]
        if entry.keys() - want[name].keys():
            diff.append("extra_fields")
        if diff:
            changed[name] = diff
    extra = have.keys() - want.keys()
    managed = sum(name.startswith("nxak2_") for name in extra)
    # A foreign config may contain arbitrary options. Never claim the whole file was verified.
    match = not (missing or changed or managed)
    return {
        "status": "match" if match else "drift",
        "missing": missing,
        "changed": changed,
        "extra_nxak2": managed,
        "unexamined_other_servers": len(extra) - managed,
        "unexamined_top_level_fields": len(data) - 1,
        "action": "无需调整所选条目。"
        if match
        else "核对所选服务开关，再用 --write 生成新文件。原文件保持不变。",
    }


async def handshake(entry, role):
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    args = entry["args"]
    if (
        entry["command"] != sys.executable
        or args[:2] != [str(Path(__file__).resolve().with_name("serve.py")), role]
        or role not in MENUS
    ):
        raise ValueError("unexpected launch command")
    params = StdioServerParameters(command=sys.executable, args=args)
    with open(os.devnull, "w", encoding="utf8") as err:  # noqa: ASYNC230 - local null device
        async with (
            stdio_client(params, errlog=err) as streams,
            ClientSession(*streams) as client,
        ):
            await client.initialize()
            tools = (await client.list_tools()).tools
            names = {t.name for t in tools}
            if not MENUS[role] <= names or len(names) != len(tools):
                raise ValueError("unexpected tool list")
            return len(names)


async def verify(generated):
    results = {}
    for name, entry in generated["mcpServers"].items():
        role = name.removeprefix("nxak2_")
        try:
            count = await asyncio.wait_for(handshake(entry, role), timeout=20)
            results[role] = {"status": "listed", "tools": count}
        except TimeoutError:
            results[role] = {"status": "timeout"}
        except Exception as exc:  # noqa: BLE001 - redact paths and continue independent services
            results[role] = {"status": "error", "type": type(exc).__name__}
    return {
        "ok": bool(results) and all(v["status"] == "listed" for v in results.values()),
        "services": results,
        "nx_actions_executed": False,
    }
