# -*- coding: utf-8 -*-
"""旧工具箱引擎（D:\\NX_MCP\\mcp-v2\\engine\\nxl.py）的接入层。

背景
----
旧工具箱（``D:\\NX_MCP``）由 node 侧的 ``server.mjs`` 声明 38 个工具，
真正干活的是 ``engine/nxl.py`` —— 1956 行、33 个 op、只依赖
``json/math/os/traceback + NXOpen``，完全自包含。

所以「合并」不需要重写任何一行建模代码：把引擎整份复制到
``src/legacy_engine/nxl.py``，再用一层路由把它接进新工具箱即可。
**旧目录全程只读，未被修改。**

这一层只做四件事
----------------
1. 懒加载 nxl（NX 进程内才 import 得到 NXOpen，纯 Python 环境导入会失败）
2. 每次调用前把执行器的当前工作零件同步给引擎（引擎用 ``STATE["part"]`` 记当前零件）
3. 文件路径参数解析到新工具箱的 workspace
4. 把返回结果里的实体 tag 注册进 ``executor.objects``，让新旧工具能互相引用对象

ID 体系说明
-----------
旧引擎用 NX 原生 ``body.Tag``（字符串数字），新工具箱用 ``body_<tag>`` 形式的
注册表 id。路由层会在结果里补上 ``object_id`` 字段，两边都能用；反过来，
旧 op 的 ``target``/``edges`` 参数只认数字 tag，这个映射不做自动转换
（避免猜错：同一个 tag 在不同零件里可能指向不同实体）。
"""

import os
import sys

# op 名 → 新工具箱里的工具名。
#
# 命名规则：**MCP 声明层（certified.py）里已经存在的名字一律不动**，
# 旧引擎改用 nx_legacy_ 前缀并存。这么做的原因很实际：
# certified.py 里每个工具的签名是写死的，桥内 handler 换了实现但声明没换，
# 调用时参数名对不上，会报一堆莫名其妙的 KeyError。宁可多一个前缀，
# 也不要制造「声明说传 sketch_id、实现却要 points」这种错位。
#
# 这 7 个是新旧语义确实不同的，两版并存，按需选：
#   nx_extrude        草图特征拉伸（sketch_id）  ↔ nx_legacy_extrude 闭合点列直接拉伸
#   nx_hole           草图 + 布尔减（body_id）    ↔ nx_legacy_hole    origin/dir + 通孔/沉头/埋头
#   nx_chamfer        edge_indices 序号           ↔ nx_legacy_chamfer 边 tag（nx_edges 给的那种）
#   nx_revolve        上游草图/轮廓式回转          ↔ nx_legacy_revolve 点列 + UF 底层回转（1872 上更稳）
#   nx_shell          上游抽壳（要 body_id）       ↔ nx_legacy_shell   旧抽壳（基本体 tag + 移除面）
#   nx_undo           撤销一步                    ↔ nx_legacy_undo   撤销 N 步
#   nx_open_part      只允许工作区内的相对路径      ↔ nx_legacy_open_part 支持任意绝对路径
_TOOL_NAMES = {
    "cyl": "nx_cylinder",
    "extrude": "nx_legacy_extrude",
    "hole": "nx_legacy_hole",
    "chamfer": "nx_legacy_chamfer",
    "revolve": "nx_legacy_revolve",
    "shell": "nx_legacy_shell",
    "undo": "nx_legacy_undo",
    "open_part": "nx_legacy_open_part",
}

# 不接进新工具箱的 op：
#   ping   —— 新工具箱已有 nx_status
#   quit   —— 会关掉用户的 NX，绝不能暴露成工具
_SKIPPED_OPS = {"ping", "quit"}

# 带文件路径参数的 op（旧 server.mjs 在 node 侧把相对路径拼到 workspace，
# 这里在桥内补上同样的行为）
_PATH_OPS = {"open_part", "import", "export", "save"}

# 旧 MCP 契约用 filename，引擎内核读 path。旧 server.mjs 在 node 侧做过这层转换，
# 现在桥内补上，否则存盘/导出会拿到空路径（表现为"存了但没写文件"）。
_PARAM_ALIASES = {"filename": "path"}

_ENGINE = None


def engine():
    """懒加载旧引擎模块，并保证同目录的 nxl 可被 import。"""
    global _ENGINE
    if _ENGINE is not None:
        return _ENGINE
    here = os.path.dirname(os.path.abspath(__file__))
    if here not in sys.path:
        sys.path.insert(0, here)
    import nxl  # noqa: F401  （同名文件就在本目录）

    _ENGINE = nxl
    return _ENGINE


def tool_name(op):
    """旧 op 名 → 新工具箱的工具名。"""
    return _TOOL_NAMES.get(op, "nx_" + op)


def op_names():
    """旧引擎里所有可接入的 op 名（按字母序）。"""
    module = engine()
    return sorted(name for name in module.HANDLERS if name not in _SKIPPED_OPS)


# ---------------------------------------------------------------- 内部实现


def _part_key(part):
    """零件身份。NX 每次取 Parts.Work 都可能返回新的包装对象，所以比 Tag 不比 is。"""
    try:
        return str(part.Tag)
    except Exception:
        return str(id(part))


def _sync_part(executor, module):
    """把执行器的当前工作零件交给引擎，并在换零件时清空撤销标记。

    引擎的 part() 在 STATE["part"] 为 None 时会自己 NewDisplay 建一个零件。
    如果不同步，用户在新工具箱里新建的零件和引擎操作的零件会是两个，
    建出来的几何会落到看不见的那一个里。
    """
    try:
        current = executor._work_part(required=False)
    except TypeError:
        current = executor._work_part()
    except Exception:
        current = None

    if current is None:
        return

    state = module.STATE
    previous = state.get("part")
    if previous is not None and _part_key(previous) != _part_key(current):
        # 换零件：旧的撤销标记对新零件无效（NX 的 mark 是零件级的）
        state["marks"] = []
    state["part"] = current


def _resolve_paths(executor, op, params):
    """先做参数别名，再把相对路径按新工具箱的 workspace 解析。"""
    from nx_mcp.runtime import NXToolError

    params = dict(params or {})
    for alias, canonical in _PARAM_ALIASES.items():
        if alias in params and canonical not in params:
            params[canonical] = params.pop(alias)

    if op not in _PATH_OPS:
        return params
    raw = params.get("path")
    if not raw:
        return params
    text = str(raw)
    if os.path.isabs(text):
        # 绝对路径是合法用法：旧工具箱一直支持导入 D 盘任意位置的文件。
        # 这里不做沙箱拦截，避免把「导入外部 STEP」这种正常需求挡掉。
        return params
    workspace = getattr(executor, "workspace", None)
    if workspace is None:
        raise NXToolError(
            "NX_WORKSPACE_NOT_CONFIGURED",
            "NX_MCP_WORKSPACE is required for file operations.",
        )
    try:
        resolved = workspace.resolve(text)
    except Exception as error:
        raise NXToolError("NX_PATH_OUTSIDE_WORKSPACE", str(error))
    secured = dict(params)
    secured["path"] = str(resolved)
    return secured


def _decorate(executor, payload):
    """给结果里的实体补注册表 id，让新工具箱的 body_id 系列工具能直接接着用。"""
    module = engine()
    if not isinstance(payload, dict):
        return payload

    targets = []
    if isinstance(payload.get("body"), dict):
        targets.append(payload["body"])
    if isinstance(payload.get("bodies"), list):
        targets.extend(item for item in payload["bodies"] if isinstance(item, dict))

    if not targets:
        return payload

    try:
        current = module.STATE.get("part")
        part_id = str(getattr(current, "FullPath", "") or getattr(current, "Name", ""))
        by_tag = {}
        for body in list(current.Bodies):
            by_tag[str(body.Tag)] = body
    except Exception:
        return payload

    for entry in targets:
        tag = str(entry.get("tag") or "")
        body = by_tag.get(tag)
        if body is None:
            continue
        try:
            reference = executor.objects.register(
                body,
                kind="body",
                name=str(getattr(body, "Name", "") or ("Body " + tag)),
                part_id=part_id,
            )
            entry["object_id"] = reference.id
        except Exception:
            continue
    return payload


def call(executor, op, params):
    """执行一条旧引擎指令，返回与旧工具箱结构一致的 dict。"""
    from nx_mcp.runtime import NXToolError

    module = engine()
    _sync_part(executor, module)
    payload = module.dispatch(op, _resolve_paths(executor, op, dict(params or {})))

    if not payload.get("ok", True):
        error = payload.get("error") or {}
        raise NXToolError(
            error.get("code") or "NX_OP_FAILED",
            error.get("message") or ("legacy op %s failed" % op),
            details=error.get("details"),
        )

    _sync_part(executor, module)
    payload = _decorate(executor, payload)
    if op in _SUM_TOTAL_OPS:
        payload = _fix_measure_total(payload)
    payload = _warn_simulation_save(op, payload)
    return payload


def _fix_measure_total(payload):
    """修正多实体测量时合计为 0 的问题。

    ``NewMassProperties`` 传进多个 body 时 1872 一律返回 0（单个 body 正常），
    旧引擎又没有兜底，于是 ``nx_measure`` 在 2 个以上实体时 total 恒为 0 ——
    看起来像"零件没体积"。这里不用改 nxl.py（保持复制件与旧目录逐字一致），
    在路由层把合计改成逐项相加，并标注来源，避免误导。
    """
    if not isinstance(payload, dict):
        return payload
    items = payload.get("bodies")
    total = payload.get("total")
    if not isinstance(items, list) or not isinstance(total, dict):
        return payload
    if total.get("volume_mm3") or total.get("mass_kg"):
        return payload  # 引擎自己算出来了，不动

    volume = 0.0
    area = 0.0
    mass = 0.0
    counted = 0
    skipped = 0
    for entry in items:
        if not isinstance(entry, dict) or entry.get("measure_error"):
            continue
        # 片体没有体积：NX 给的是包围体积（可能比整个零件还大），计入合计会离谱
        if entry.get("solid") is False:
            skipped += 1
            continue
        volume += float(entry.get("volume_mm3") or 0.0)
        area += float(entry.get("area_mm2") or 0.0)
        mass += float(entry.get("mass_kg") or 0.0)
        counted += 1
    if not counted:
        return payload
    payload["total"] = {
        "volume_mm3": round(volume, 3),
        "area_mm2": round(area, 3),
        "mass_kg": round(mass, 6),
        "bodies_counted": counted,
        "sheets_excluded": skipped,
        # 逐项相加与"整体合并测量"不是一回事（重叠部分会重复计），标清楚来源
        "note": "sum of per-body values (NX returns 0 for multi-body mass properties)",
    }
    return payload


_SUM_TOTAL_OPS = {"measure"}

# 保存/导出这些会写盘的操作，事前要认出"当前是仿真零件"
_FILE_OPS = {"save", "export"}


def _is_simulation_part(part):
    """判断当前零件是不是运动仿真零件（motion_N.sim）。

    判据是三条同时成立：自己没有实体（几何都在被链接的主零件里）、
    装配里有子组件、并且 MotionManager 里真的建过连杆或解算方案——
    **普通零件的 ``part.MotionManager`` 属性也恒非 None**（实测装配体上
    solutions=0 / links=0），所以不能只判断属性存在；只看名字前缀
    motion_ 也不可靠，用户完全可以建一个叫 motion_base 的普通零件。
    """
    if part is None:
        return False
    try:
        if len(list(part.Bodies)):
            return False
        children = part.ComponentAssembly.RootComponent.GetChildren()
        if not len(children):
            return False
        manager = getattr(part, "MotionManager", None)
        if manager is None:
            return False
        return bool(len(list(manager.MotionSolutions))) or bool(
            len(list(manager.Links))
        )
    except Exception:
        return False


def _warn_simulation_save(op, payload):
    """在仿真零件上存盘/导出的结果里补一条说明。

    实测：保存 motion_N 要连带保存被链接的主零件，耗时会超过桥的读窗口，
    MCP 侧表现为 ``NX_PROTOCOL_ERROR: bridge returned an invalid response``，
    但**文件其实已经写出来了**，而且 NX 会给文件名补上 ``.sim.prt`` 后缀。
    不写这句提示的话，用户只会看到一个协议错误，以为操作失败。
    """
    if op not in _FILE_OPS or not isinstance(payload, dict):
        return payload
    if not payload.get("ok", True):
        return payload
    if not _is_simulation_part(_current_part()):
        return payload
    payload["simulation_part"] = True
    payload["warning"] = (
        "Saved a motion simulation part: NX also writes the linked master part, "
        "so the call can exceed the bridge read window and surface as a protocol "
        "error even though the file was written. NX appends '.sim.prt' to the name."
    )
    return payload


def _current_part():
    module = engine()
    return module.STATE.get("part")


def make_handler(op):
    """生成一个绑到 op 上的 handler，签名接受任意关键字参数。"""

    def handler(self, **kwargs):
        return call(self, op, kwargs)

    handler.__name__ = tool_name(op)
    return handler


def install(executor, protected=None):
    """把所有旧 op 挂到执行器上。

    Args:
        protected: 绝不被覆盖的工具名集合，通常是新工具箱的原生 handler
            （``NXOpenExecutor.__init__`` 里注册的那 22 个）加上 MCP 声明层
            已有的工具名。调用方要在装 nx_ext 之前取原生快照，
            否则上游 legacy 工具也会被当成「已有的」而挡住判断。

    Returns:
        (installed, kept)：新装上的名字，以及因为重名而保留原实现的说明。
    """
    handlers = getattr(executor, "_handlers", None)
    if handlers is None:
        raise RuntimeError("executor has no _handlers table")

    keep = set(protected or ())
    installed = []
    kept = []
    for op in op_names():
        name = tool_name(op)
        # 只看 protected：那是 MCP 声明层真正写死了签名的工具。
        # 上游 tools/*.py 里那些「同名但没被 certified.py 声明」的 handler
        # （nx_boolean / nx_pattern）正好相反 —— MCP 层声明的是旧契约，
        # 所以必须让旧引擎覆盖它们，否则参数对不上。
        if name in keep:
            kept.append(name)
            continue
        handler = make_handler(op)
        bound = handler.__get__(executor, type(executor))
        setattr(executor, name, bound)
        handlers[name] = bound
        installed.append(name)
    return installed, kept
