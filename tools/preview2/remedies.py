"""Stable, local guidance only. No model, process, file or configuration operations."""

_DISCOVERY = {
    "select_session": "有多个 NX 进程，请核对目标会话，暂不读取工作件。",
    "resolve_session_mismatch": "前台进程与目标安装不匹配，请核对 NX 路径和进程。",
    "provide_install_root": "未识别到 NX 主程序，请指定可信的本机安装根目录。",
    "select_installation": "发现多套 NX，请明确指定目标安装目录。",
    "check_explicit_root": "所选安装与指定目录不一致，请重新核对路径。",
    "rescan_session": "检测期间进程发生变化，请在会话稳定后重新检查。",
    "check_discovery_environment": "无法完成安装探测，请检查本机 PowerShell 和安装目录访问权限。",
}
_FRONT = {
    "select_session": _DISCOVERY["select_session"],
    "resolve_session_mismatch": _DISCOVERY["resolve_session_mismatch"],
    "start_matching_nx": "需要前台读取时，请启动目标版本的 NX。",
    "resolve_multiple_grants": "只读授权无法唯一匹配，请先核对会话和授权。",
    "check_read_only_grant": "未确认只读授权，请核对桥是否加载、已获准且仍在有效期内。",
    "check_bridge_or_grant": "只读请求未完成，请检查桥版本、授权和 NX 响应状态。",
    "check_heartbeat": "心跳校验未通过，请核对目标进程和只读桥。",
    "open_test_part": "当前没有工作件，请在测试会话中打开测试件。",
    "check_units_or_bridge_version": "无法确认单位，请核对零件单位和只读桥版本，不要猜测单位。",
    "check_work_part_identity": "无法确认工作件标识，请核对目标零件和桥版本。",
    "recheck_session_and_part": "读取期间会话或工作件信息不一致，请丢弃本次读数并核对目标。",
    "check_part_info": "未能核实实体数，请检查目标零件和本机接口。",
    "update_read_only_bridge": "旧桥未返回计数对应的工作件标识，请在新 NX 会话中验证新版只读桥。",
    "read_only_ready": "已核实工作件单位和实体数，仅限本次只读检查。",
}
_BACK = {
    "check_runner_path": "后台执行器缺失或路径异常，请检查目标安装的 NXBIN 或 UGII 下的 run_journal.exe。",
    "not_run": "尚未启动后台检查。确认可占用许可后，可单独验证空会话。",
    "timeout": "后台检查超时，请核对进程和日志，不要自动重试。",
    "runner_error": "后台执行器异常退出，请检查本机日志，不要自动重试。",
    "unconfirmed": "后台会话未确认，请核对执行器及回执，不要自动重试。",
    "empty_session_verified": "仅验证了后台空会话，建模许可及实际建模能力仍待核实。",
}


def _entry(scope, table, code):
    if not isinstance(code, str) or code not in table:
        return {"scope": scope, "code": "manual_review",
                "message": "诊断信息不足，请人工核对，暂不执行操作。"}
    return {"scope": scope, "code": code, "message": table[code]}


def instructions(diagnostic: dict) -> list[dict]:
    """Translate a diagnose.py report. Never echo arbitrary strings from the report."""
    if not isinstance(diagnostic, dict) or diagnostic.get("schema", 1) != 1:
        return [_entry("discovery", {}, None)]
    if "foreground" not in diagnostic and "background" not in diagnostic:
        return [_entry("discovery", _DISCOVERY, diagnostic.get("next_action"))]

    fg = diagnostic.get("foreground")
    bg = diagnostic.get("background")
    fg = fg if isinstance(fg, dict) else {}
    bg = bg if isinstance(bg, dict) else {}
    front = fg.get("next_action")
    if front == "read_only_ready" and not (
        fg.get("connected") is True and fg.get("read_grant") == "confirmed"
        and fg.get("work_part") is True and fg.get("units") in ("mm", "in")
        and fg.get("units_api") == "verified" and fg.get("bodies_api") == "verified"
        and type(fg.get("body_count")) is int and 0 <= fg["body_count"] <= 10000
    ):
        front = None

    back = bg.get("execution")
    if back not in ("timeout", "runner_error", "unconfirmed"):
        if bg.get("runner_present") is False or bg.get("next_action") == "check_runner_path":
            back = "check_runner_path"
        elif bg.get("runner_present") is not True:
            back = None
        elif back == "empty_session_verified" and bg.get("license") != "session_only":
            back = None
    return [_entry("foreground", _FRONT, front), _entry("background", _BACK, back)]
