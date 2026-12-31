"""Bounded lookup of local V2 call sites and troubleshooting hints."""

import ast
from pathlib import Path

SOURCES = (
    "box_journal.py",
    "task_journal.py",
    "solid_ops.py",
    "engineering.py",
    "workshop.py",
    "production.py",
    "background_journal.py",
)


def term(query):
    value = query.strip().casefold()
    if not 2 <= len(value) <= 256:
        raise ValueError("use 2..256 characters")
    return value


def dev_api_examples(query: str) -> dict[str, object]:
    """Find up to five example calls in fixed V2 Journal sources. No execution evidence."""
    needle = term(query)
    matches = []
    for name in SOURCES:
        source = Path(__file__).with_name(name).read_text(encoding="utf8")
        for node in ast.walk(ast.parse(source)):
            if not isinstance(node, ast.Call) or not isinstance(
                node.func, ast.Attribute
            ):
                continue
            member = ast.unparse(node.func)
            if needle in member.casefold():
                matches.append(
                    (
                        needle != node.func.attr.casefold(),
                        name,
                        node.lineno,
                        ast.unparse(node)[:300],
                    )
                )
    matches.sort()
    return {
        "examples": [
            {"source": name, "line": line, "call": call}
            for _, name, line, call in matches[:5]
        ],
        "partial": len(matches) > 5,
        "execution_verified": False,
    }


HINTS = (
    (
        ("timeout", "timed out", "超时", "interrupted"),
        "uncertain",
        "先查任务回执、NX 进程和目标零件，结果未知时不要重发写请求。",
    ),
    (
        ("snapshot", "selection changed", "foreign face", "快照"),
        "selection",
        "重新读取当前工作部件的实体、边或面，核对标签后重新选择。",
    ),
    (
        ("conflicting constraints", "约束冲突"),
        "draft",
        "用 nx_sketch_status 检查对边尺寸和水平、垂直约束，原草稿仍保留。",
    ),
    (
        ("license", "licence", "许可证"),
        "license",
        "核对当前会话的模块授权，暂停依赖该模块的操作。",
    ),
    (
        ("attributeerror", "has no attribute", "overload", "typeerror", "重载"),
        "binding",
        "检查 nx_live_capabilities 和本机 Python 绑定，勿直接套用 .NET 或 C++ 声明。",
    ),
    (
        ("journal unavailable", "connectionrefused", "session missing", "连接失败"),
        "session",
        "在测试件播放 nxak2_journal.py，核对安装标识和会话窗口。",
    ),
    (
        ("dev_api_index", "rebuild index", "索引"),
        "index",
        "确认安装目录和文档来源后重建该版本的索引。",
    ),
)


def dev_api_errors(query: str) -> dict[str, object]:
    """Classify a short sanitized error by keyword. Never run repairs or repeat writes."""
    needle = term(query)
    for words, category, hint in HINTS:
        if any(w in needle for w in words):
            return {"category": category, "suggestion": hint, "automatic_retry": False}
    return {
        "category": "unknown",
        "suggestion": "保留脱敏报错和任务编号，核查本机版本与回执。",
        "automatic_retry": False,
    }
