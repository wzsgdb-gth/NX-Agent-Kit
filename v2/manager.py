"""Optional desktop for safe V2 setup. Workers never touch Tk or submit NX jobs."""

import asyncio
import json
import os
import queue
import threading
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

import adapt
import background_batch
import doctor
from resident import client

SAMPLE = Path(__file__).resolve().parent / "examples" / "profile-parts.json"
SHAPES = {
    "plate": "孔板",
    "compound": "组合建模",
    "parametric": "参数化组合件",
    "native_shaft": "原生关联空心轴",
    "native_sketch": "原生草图拉伸",
    "native_bearing": "关联轴承座",
    "native_pattern": "镜像阵列孔板",
    "native_nodes": "原生阵列镜像孔板",
    "native_edit": "原生参数副本修改",
    "native_hub": "原生关联凸台轮毂",
    "array_plate": "倒角阵列孔板",
    "extrude": "轮廓拉伸",
    "revolve": "旋转体",
    "arc_extrude": "圆弧拉伸",
    "box": "长方体",
    "sphere": "球体",
    "cylinder": "圆柱",
    "cone": "圆锥",
    "shaft": "阶梯轴",
    "tube": "套筒",
    "flange": "法兰",
    "vpulley": "带轮毛坯",
    "keyed_pulley": "带键槽带轮",
}


class Hint(ValueError):
    """Only fixed, operator-facing guidance should be shown in the GUI."""


@dataclass
class Result:
    title: str
    note: str
    rows: list
    state: str = "完成"
    choices: tuple = ()


def run(action, selected="", item=""):
    if action == "scan":
        candidates = tuple(str(p) for p in adapt.discover())
        note = (
            "已选中唯一安装。点击「检查环境」继续。"
            if len(candidates) == 1
            else "请选择一套安装，再运行环境诊断。"
            if candidates
            else "可直接点击「一键预览四件套」。如已安装 NX，请手动选择含 NXBIN 或 UGII 的目录。"
        )
        return Result(
            f"发现 {len(candidates)} 套 NX 安装",
            note,
            [(f"安装 {i}", p) for i, p in enumerate(candidates, 1)],
            choices=candidates,
        )

    root = None
    if selected and action not in ("sample", "parametric"):
        root = Path(selected).resolve(strict=True)
        if not adapt.installed(root):
            raise Hint("请选择含 NXBIN 或 UGII 的 NX 安装根目录。")
    if action in ("sample", "preview", "parametric"):
        source = (SAMPLE.with_name("parametric-parts.json") if action == "parametric"
                  else SAMPLE if action == "sample" else Path(item))
        plan = background_batch.preview(source, root)
        rows = []
        for i, entry in enumerate(plan["items"], 1):
            request = entry["request"]
            params = request.get(
                "params", {k: v for k, v in request.items() if k != "shape"}
            )
            rows.append(
                (
                    f"{i:02d}   {SHAPES.get(request['shape'], request['shape'])}    ·    {entry['expected_mm3']:,.3f} mm³",
                    json.dumps(params["variables"] if request["shape"] == "parametric" else params, ensure_ascii=False),
                )
            )
        rows.append(("计划指纹", plan["fingerprint"]))
        scope = "已绑定所选安装" if root else "未绑定安装"
        if action in ("sample", "parametric"):
            scope = "随附样例，未绑定安装"
        return Result(
            f"{len(plan['items'])} 个零件  ·  理论体积",
            scope + "。仅检查参数，不创建任务，不占用 NX 许可。",
            rows,
            "仅预览",
        )
    if not root:
        raise Hint("请先选择 NX 安装目录。")

    if action == "diagnose":
        data = adapt.report(root)
        if data["selection"] != "unique":
            raise Hint("安装目录已改变，请重新扫描。")
        info = data["installations"][0]
        rows = [
            ("外部 Python", data["python"]),
            ("MCP SDK", data["mcp"] or "未安装"),
            ("目录版本线索", info["directory_version_hint"] or "未知"),
            ("安装标识", info["installation_id"]),
        ]
        rows.extend(
            (title, "已发现" if info[key] else "未发现")
            for key, title in [
                ("xml", "NXOpen XML"),
                ("hxx", "NXOpen HXX"),
                ("runner", "后台 Journal 运行器"),
            ]
        )
        rows.extend(("建议", f["action"]) for f in data["plan"]["findings"])
        return Result(
            "环境诊断",
            "已检查本机文件和依赖。实际版本与 NXOpen 可用性仍需实机确认。",
            rows,
            "待检查" if not data["mcp"] else "完成",
        )

    if action in ("verify", "save"):
        config = adapt.config(root)
        entries = config["mcpServers"]
        if (
            not {"nxak2_runtime", "nxak2_adapt"}
            <= entries.keys()
            <= {"nxak2_runtime", "nxak2_adapt", "nxak2_api"}
        ):
            raise Hint("检测到非预期的服务菜单，已取消。")
        out = None
        if action == "save":
            out = Path(item)
            if out.suffix.lower() != ".json" or out.is_symlink() or out.exists():
                raise Hint("请使用尚不存在的 .json 文件名，已有配置不会被覆盖。")
        check = asyncio.run(doctor.verify(config))
        rows = []
        for role, service in check["services"].items():
            rows.append(
                (
                    role,
                    f"{service['tools']} 个工具"
                    if service["status"] == "listed"
                    else "握手超时"
                    if service["status"] == "timeout"
                    else "握手失败",
                )
            )
        if not check["ok"]:
            return Result(
                "服务验证未通过",
                "请检查 V2 虚拟环境与 MCP 依赖。未生成配置。",
                rows,
                "未通过",
            )
        if out:
            fd = os.open(
                out,
                os.O_CREAT | os.O_EXCL | os.O_WRONLY | getattr(os, "O_BINARY", 0),
                0o600,
            )
            with os.fdopen(fd, "w", encoding="utf8") as f:
                json.dump(config, f, indent=2, ensure_ascii=False)
            if doctor.audit(out, config)["status"] != "match":
                raise Hint("写入后检查失败，请勿导入本次文件。")
            rows.append(("本机文件", str(out)))
            return Result(
                "独立配置已生成",
                "请在客户端导入此 JSON。文件包含本机路径，请勿上传。",
                rows,
            )
        return Result(
            "服务握手通过", "已列出工具，未调用 NX。生成配置时会再次验证。", rows
        )

    if action == "discover":
        report = client.discover(root)
        choices = tuple(c["profile"] for c in report["candidates"])
        rows = [
            (f"进程 {c['pid_hint'] or '未知'}  ·  协议 {c['protocol']}", c["profile"])
            for c in report["candidates"]
        ]
        note = (
            "对照 NX 输出选择会话，再检查心跳。候选记录可能已失效。"
            if choices
            else "请在 NX 测试会话加载并授权只读插件，再重新发现。"
        )
        if report["partial"]:
            note += " 仅列出前 32 项。"
        return Result(f"发现 {len(choices)} 个候选会话", note, rows, "待核对", choices)

    if action == "heartbeat":
        if not item:
            raise Hint("请先发现并手动选择会话。")
        reply = client.ask(root, item, "nx_status")
        status = reply.get("result") or {}
        if status.get("connected") is not True:
            raise Hint("NX 未返回有效心跳。请检查界面状态和授权有效期。")
        return Result(
            "常驻会话已响应",
            "本次只读查询成功。会话可能过期，请在需要时重新确认。",
            [
                ("检查时间", datetime.now().strftime("%H:%M:%S")),
                ("本次会话", item),
                ("进程", str(status.get("session_pid", "未知"))),
                ("当前工作件", "已打开" if status.get("work_part") else "未打开"),
            ],
        )
    raise Hint("未知操作。")


def worker(messages, action, selected, item):
    try:
        result = run(action, selected, item)
    except Hint as exc:
        result = Result("操作未完成", str(exc), [], "未通过")
    except Exception:  # noqa: BLE001 - keep private paths and malformed inputs out of the UI
        hint = {
            "parametric": "请检查 examples 下的 parametric-parts.json 是否完整。",
            "sample": "无法读取随附四件套。请检查 examples 下的 profile-parts.json 是否完整。",
            "preview": "请检查 JSON 结构、参数和文件大小。仅支持 1 至 12 项，最大 32 KiB。",
            "heartbeat": "请检查插件、会话标识和授权。重新发现后再手动选择。",
            "save": "请确认目标文件不存在、目录可写，并检查 MCP 依赖。",
            "verify": "请检查所选安装和外部 Python 的 MCP 依赖。",
        }.get(action, "请核对本机目录、访问权限和安装状态后重试。")
        result = Result("操作未完成", hint, [], "未通过")
    messages.put((action, result))


class Manager:
    def __init__(self, window, auto_scan=True):
        import tkinter as tk
        from tkinter import filedialog, ttk

        self.dialog = filedialog
        self.window = window
        self.busy = False
        self.messages = queue.Queue()
        self.controls = []
        self.session_options = ()
        self.expiry = None
        self.root = tk.StringVar(window)
        self.profile = tk.StringVar(window)
        self.status = tk.StringVar(window, value="就绪")
        self.title = tk.StringVar(window, value="开始使用")
        self.note = tk.StringVar(
            window, value="选择本机 NX 目录，检查环境，然后生成独立的客户端配置。"
        )
        window.title("NX-Agent-Kit   /   V2 本地管理器")
        window.configure(bg="#eef3f8")
        window.geometry(
            f"{min(980, window.winfo_screenwidth() - 40)}x{min(700, window.winfo_screenheight() - 80)}"
        )
        window.minsize(720, 540)
        window.columnconfigure(0, weight=1)
        window.rowconfigure(2, weight=1)
        window.protocol("WM_DELETE_WINDOW", self.close)
        style = ttk.Style(window)
        style.theme_use("clam")
        family = "Microsoft YaHei UI" if os.name == "nt" else "TkDefaultFont"
        normal = (family, -14)
        style.configure(
            "TButton",
            font=normal,
            padding=(10, 5),
            background="#eef3f8",
            foreground="#173350",
            borderwidth=0,
        )
        style.map(
            "TButton",
            background=[("active", "#dae7f5"), ("disabled", "#edf1f6")],
            foreground=[("disabled", "#8394a7")],
        )
        style.configure("Accent.TButton", background="#1061bc", foreground="white")
        style.map(
            "Accent.TButton",
            background=[("disabled", "#d5e3f0"), ("active", "#004993")],
        )
        style.configure("TCombobox", padding=6, arrowsize=16)
        style.map("TCombobox", fieldbackground=[("readonly", "white")])
        style.configure(
            "Horizontal.TProgressbar",
            background="#20bfa7",
            troughcolor="#dce7f0",
            borderwidth=0,
        )
        header = tk.Frame(window, bg="#142e4c", padx=22, pady=14)
        header.grid(row=0, column=0, sticky="ew")

        def label(parent, text, size=14, color="#173350", bold=False):
            return tk.Label(
                parent,
                text=text,
                fg=color,
                bg=parent["bg"],
                font=(family, -size, "bold" if bold else "normal"),
                anchor="w",
            )

        label(header, "NX-Agent-Kit", 23, "white", True).pack(side="left")
        label(header, "   /   本地管理器   V2", 15, "#aecce8").pack(side="left")
        label(header, "●   不写入模型", 14, "#68e1cd", True).pack(side="right")
        bar = tk.Frame(window, bg="white", padx=20, pady=12)
        bar.grid(row=1, column=0, sticky="ew")
        bar.columnconfigure(1, weight=1)
        label(bar, "NX 安装", 14, bold=True).grid(row=0, column=0, padx=(0, 14))
        self.roots = ttk.Combobox(
            bar, textvariable=self.root, state="readonly", font=normal
        )
        self.roots.grid(row=0, column=1, sticky="ew")
        self.roots.bind("<<ComboboxSelected>>", self.clear)

        def button(parent, text, cmd, accent=False):
            widget = ttk.Button(
                parent,
                text=text,
                style="Accent.TButton" if accent else "TButton",
                command=cmd,
            )
            self.controls.append(widget)
            return widget

        button(bar, "选择目录", self.select).grid(row=0, column=2, padx=(8, 5))
        button(bar, "重新扫描", lambda: self.start("scan")).grid(row=0, column=3)
        body = tk.Frame(window, bg="#eef3f8")
        body.grid(row=2, column=0, sticky="nsew", padx=18, pady=15)
        body.columnconfigure(1, weight=1)
        body.rowconfigure(0, weight=1)
        nav = tk.Frame(body, bg="white", padx=14, pady=9)
        nav.grid(row=0, column=0, sticky="ns", padx=(0, 14))

        def group(text):
            label(nav, text, 13, "#53718e", True).pack(fill="x", pady=(6, 5))

        def navbutton(text, cmd, accent=False):
            widget = button(nav, text, cmd, accent)
            widget.pack(fill="x", pady=(0, 3))
            return widget

        group("01    本机设置")
        self.setup_buttons = [
            navbutton("检查环境", lambda: self.start("diagnose"), True),
            navbutton("验证 MCP 服务", lambda: self.start("verify")),
            navbutton("新建独立配置…", self.save),
        ]
        group("02    常驻只读插件")
        self.setup_buttons.append(navbutton("发现会话", lambda: self.start("discover")))
        self.sessions = ttk.Combobox(
            nav,
            textvariable=self.profile,
            width=29,
            state="readonly",
            font=("Consolas", -13),
        )
        self.sessions.pack(fill="x", pady=(0, 5))
        self.sessions.bind("<<ComboboxSelected>>", self.choose_profile)
        self.heartbeat = navbutton(
            "检查心跳", lambda: self.start("heartbeat", self.profile.get())
        )
        group("03    离线预览")
        self.sample = navbutton("一键预览四件套", lambda: self.start("sample"), True)
        navbutton("参数化零件预览", lambda: self.start("parametric"))
        navbutton("预览批处理计划…", self.preview)
        pane = tk.Frame(body, bg="white", padx=20, pady=16)
        pane.grid(row=0, column=1, sticky="nsew")
        pane.columnconfigure(0, weight=1)
        pane.rowconfigure(3, weight=1)
        heading = label(pane, "", 21, bold=True)
        heading.configure(textvariable=self.title)
        heading.grid(row=0, column=0, sticky="ew")
        helptext = label(pane, "", 14, "#516b83")
        helptext.configure(textvariable=self.note, justify="left", wraplength=400)
        helptext.grid(row=1, column=0, sticky="ew", pady=(7, 14))
        pane.bind(
            "<Configure>",
            lambda e: helptext.configure(wraplength=max(e.width - 50, 200)),
        )
        self.progress = ttk.Progressbar(pane, mode="indeterminate", length=100)
        self.progress.grid(row=2, column=0, sticky="ew", pady=(0, 10))
        self.output = tk.Text(
            pane,
            wrap="char",
            width=1,
            height=1,
            relief="flat",
            borderwidth=0,
            font=normal,
            foreground="#1d3958",
            selectbackground="#195ba2",
            padx=3,
        )
        self.output.grid(row=3, column=0, sticky="nsew")
        scroll = ttk.Scrollbar(pane, command=self.output.yview)
        scroll.grid(row=3, column=1, sticky="ns")
        self.output.configure(yscrollcommand=scroll.set)
        self.output.tag_configure(
            "key", font=(family, -13, "bold"), foreground="#14655e", spacing1=7
        )
        self.output.tag_configure("value", spacing3=7)
        self.badge = label(pane, "", 13, "#14655e", True)
        self.badge.configure(textvariable=self.status)
        self.badge.grid(row=4, column=0, sticky="ew", pady=(8, 0))
        self.clear()
        if auto_scan:
            self.start("scan")

    def refresh_controls(self):
        for button in self.setup_buttons:
            button.configure(state="normal" if self.root.get() else "disabled")
        self.heartbeat.configure(
            state="normal" if self.profile.get() in self.session_options else "disabled"
        )
        self.sessions.configure(
            values=self.session_options,
            state="readonly" if self.session_options else "disabled",
        )

    def choose_profile(self, event=None):
        self.refresh_controls()
        self.render(
            Result(
                "会话待核对",
                "确认标识与 NX 输出一致后再点击「检查心跳」。",
                [("选择的会话", self.profile.get())],
                "待核对",
            )
        )

    def clear(self, event=None):
        self.session_options = ()
        self.profile.set("")
        self.refresh_controls()
        self.render(
            Result(
                "开始使用",
                "请选择测试环境。管理器不会自动启动 NX 或提交建模任务。",
                [
                    (
                        "本机设置",
                        "检查 Python、NXOpen 文档与后台 Journal 运行器，再验证 MCP 服务。",
                    ),
                    ("常驻连接", "已加载只读插件时，可对照 NX 输出选择对应会话。"),
                    ("离线预览", "不安装 NX 也能检查批处理计划的形状参数和理论体积。"),
                ],
                "就绪",
            )
        )

    def select(self):
        path = self.dialog.askdirectory(
            parent=self.window, title="选择 NX 安装根目录", mustexist=True
        )
        if path:
            self.root.set(path)
            self.clear()
            self.start("diagnose")

    def save(self):
        path = self.dialog.asksaveasfilename(
            parent=self.window,
            title="新建独立配置（不覆盖已有文件）",
            defaultextension=".json",
            initialfile="nxak2.local.json",
            filetypes=[("JSON", "*.json")],
        )
        if path:
            self.start("save", path)

    def preview(self):
        path = self.dialog.askopenfilename(
            parent=self.window,
            title="选择批处理计划",
            initialdir=str(Path(__file__).resolve().parent / "examples"),
            filetypes=[("JSON", "*.json")],
        )
        if path:
            self.start("preview", path)

    def start(self, action, item=""):
        if self.busy:
            return
        self.busy = True
        selected = self.root.get()
        if action in ("scan", "discover"):
            self.session_options = ()
            self.profile.set("")
        for widget in [*self.controls, self.roots, self.sessions]:
            widget.configure(state="disabled")
        self.context = (selected, self.profile.get())
        self.render(Result("处理中", "正在本机检查，请稍候。", [], "运行中"))
        self.progress.start(12)
        threading.Thread(
            target=worker, args=(self.messages, action, selected, item), daemon=True
        ).start()
        self.window.after(60, self.poll)

    def poll(self):
        try:
            action, result = self.messages.get_nowait()
        except queue.Empty:
            self.window.after(60, self.poll)
            return
        self.busy = False
        self.progress.stop()
        for widget in self.controls:
            widget.configure(state="normal")
        self.roots.configure(state="readonly")
        if self.context != (self.root.get(), self.profile.get()):
            self.clear()
            return
        if action == "scan":
            self.roots.configure(values=result.choices)
            self.root.set(result.choices[0] if len(result.choices) == 1 else "")
        if action == "discover":
            self.session_options = result.choices
        if action == "heartbeat" and result.state == "未通过":
            self.session_options = ()
            self.profile.set("")
        self.refresh_controls()
        self.render(result)
        if action == "heartbeat" and result.state == "完成":
            self.expiry = self.window.after(30000, self.expire_heartbeat)

    def expire_heartbeat(self):
        self.expiry = None
        self.render(
            Result(
                "请重新检查心跳",
                "上次心跳已超过 30 秒，当前连接状态未知。",
                [],
                "待核对",
            )
        )

    def render(self, result):
        if self.expiry is not None:
            self.window.after_cancel(self.expiry)
            self.expiry = None
        self.title.set(result.title)
        self.note.set(result.note)
        self.status.set(result.state)
        self.badge.configure(
            fg="#b44628"
            if result.state in ("未通过", "待检查", "待核对")
            else "#14655e"
        )
        self.output.configure(state="normal")
        self.output.delete("1.0", "end")
        for key, value in result.rows:
            self.output.insert("end", key + "\n", "key")
            self.output.insert("end", value + "\n", "value")
        self.output.yview_moveto(0)
        self.output.configure(state="disabled")

    def close(self):
        if self.busy:
            self.status.set("当前操作结束后可关闭")
        else:
            self.window.destroy()


def main():
    try:
        import tkinter as tk
    except ImportError:
        raise SystemExit("请使用带 Tcl/Tk 的外部 Python 3.12。") from None
    window = tk.Tk()
    Manager(window)
    window.mainloop()


if __name__ == "__main__":
    main()
