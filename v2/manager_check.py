"""Opt-in K acceptance through the project's own hidden Tk Manager."""
import gc
import hashlib
import json
import math
import os
from pathlib import Path
import re
import sys
import time

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import manager

# Independent analytical volumes from BACKGROUND_BATCH.md in sample order.
VOLUMES = {
    "plate": 120000 - 1280 * math.pi,
    "extrude": 36000 - 375 * math.pi,
    "revolve": 9000 * math.pi,
    "arc_extrude": 2700 * math.pi,
}


def _require(condition):
    if not condition:
        raise ValueError("manager acceptance failed")


def _configs(output):
    snapshots = {}
    for folder in {HERE, HERE.parent, output.parent}:
        for path in folder.glob("*.local.json"):
            if path == output:
                continue
            _require(path.is_file() and path.resolve(strict=True) == path)
            before = path.stat()
            with path.open("rb") as stream:
                digest = hashlib.file_digest(stream, "sha256").hexdigest()
            snapshots[path] = (before.st_ino, before.st_mtime_ns, digest)
    return snapshots


def _action(app, label, state="完成", output=None, explicit=False):
    (button,) = [w for w in app.controls if w.cget("text") == label]
    _require(not app.busy and not button.instate(["disabled"]))
    if explicit:
        _require(label == "检查环境")
        app.start("diagnose")
    elif output is None:
        button.invoke()
    else:
        # The caller supplies the filename instead of displaying a native chooser.
        _require(label == "新建独立配置…")
        app.start("save", str(output))
    _require(app.busy)
    deadline = time.monotonic() + 90
    while app.busy and time.monotonic() < deadline:
        app.window.update()
        time.sleep(0.01)
    _require(not app.busy and app.status.get() == state)
    lines = app.output.get("1.0", "end-1c").splitlines()
    _require(len(lines) % 2 == 0)
    return list(zip(lines[::2], lines[1::2]))


def _preview(rows):
    _require(len(rows) == 5 and rows[-1][0] == "计划指纹")
    plan = manager.background_batch.preview(manager.SAMPLE)
    _require(rows[-1][1] == plan["fingerprint"] and len(plan["items"]) == 4)
    for index, (shape, volume) in enumerate(VOLUMES.items(), 1):
        entry = plan["items"][index - 1]
        title, text = rows[index - 1]
        _require(entry["request"]["shape"] == shape)
        _require(json.loads(text) == entry["request"]["params"])
        _require(math.isclose(entry["expected_mm3"], volume, rel_tol=1e-12))
        _require(title == f"{index:02d}   {manager.SHAPES[shape]}    ·    {volume:,.3f} mm³")
    return dict(VOLUMES)


def _services(rows, config):
    names = {key.removeprefix("nxak2_") for key in config["mcpServers"]}
    _require({"adapt", "runtime"} <= names <= {"adapt", "runtime", "api"})
    _require(len(rows) == len(names) and set(dict(rows)) == names)
    counts = {}
    for role, value in rows:
        _require(re.fullmatch(r"[1-9][0-9]* 个工具", value))
        counts[role] = int(value.split()[0])
    return counts


def _exercise(app, root, output):
    _action(app, "重新扫描")
    choices = [Path(path) for path in app.roots["values"]]
    if root in choices:
        selection = "scanned"
        app.roots.current(choices.index(root))
        app.roots.event_generate("<<ComboboxSelected>>")
        app.window.update()
    else:
        selection = "explicit"
        _require(manager.adapt.installed(root))
        app.root.set(str(root))
        app.clear()
    _require(Path(app.root.get()) == root)
    info = dict(_action(app, "检查环境", explicit=selection == "explicit"))
    _require(info["安装标识"] == manager.adapt.identifier(root))
    _require(info["MCP SDK"] not in ("", "未安装"))
    config = manager.adapt.config(root)
    counts = _services(_action(app, "验证 MCP 服务"), config)
    saved = _action(app, "新建独立配置…", output=output)
    _require(saved[-1] == ("本机文件", str(output)))
    _require(_services(saved[:-1], config) == counts)
    _require(manager.doctor.audit(output, config)["status"] == "match")
    _require(json.loads(output.read_bytes()) == config)
    volumes = _preview(_action(app, "一键预览四件套", "仅预览"))
    _require("未绑定安装" in app.note.get() and Path(app.root.get()) == root)
    return {"ok": True, "selection": selection, "installation_count": len(choices), "diagnosis": "matched",
            "services": counts, "config": "match", "volumes_mm3": volumes}


def _hidden(root, output):
    import tkinter as tk

    window = tk.Tk()
    try:
        window.withdraw()
        return _exercise(manager.Manager(window, auto_scan=False), root, output)
    finally:
        window.destroy()


def check(root: Path, output: Path) -> dict:
    """Perform K once, retaining the new independent JSON only. Never submit jobs."""
    try:
        for path in (root, output):
            _require(path.is_absolute() and not path.drive.startswith("\\")
                     and ":" not in str(path)[len(path.drive):] and path.resolve() == path)
        _require(root.is_dir() and output.parent.is_dir() and output.suffix.lower() == ".json")
        _require(not os.path.lexists(output))
        before = _configs(output)
        try:
            result = _hidden(root, output)
        finally:
            gc.collect()  # Release Tk cycles on this thread, before any later worker.
            _require(_configs(output) == before)
        return dict(result, existing_configs_unchanged=True, existing_config_count=len(before))
    except Exception:
        raise ValueError("manager_check_failed") from None
