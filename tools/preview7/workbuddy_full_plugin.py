"""Assemble a local 07.62 WorkBuddy plugin for the verified 07.60 V2 engine.

The output embeds local NX and Python locations. This CLI only builds a new
directory and ZIP. Registration and client permissions remain independent.
"""
import argparse
from copy import deepcopy
import hashlib
import json
from pathlib import Path
import sys
import zipfile

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parent))

import rehearse_workbuddy as migration
import workbuddy_release_plugin as previous
from workbuddy_release_plugin import ENGINE, NAME, checked_sources, require, wb

VERSION = "0.7.62"
SKILL = "skills/nxak-v2-modeling/SKILL.md"
MANIFEST = ".codebuddy-plugin/plugin.json"
PATHS = {MANIFEST, "mcp.json", "ai.workbuddy/assets/icon.svg", "README.md", SKILL}
FOLDERS = {".codebuddy-plugin", "ai.workbuddy", "ai.workbuddy/assets", "skills", "skills/nxak-v2-modeling"}
FLAGS = ["--background", "--gui", "--live", "--inspect", "--model", "--queries", "--edit"]


def render(package, root, version=VERSION):
    require(version == VERSION)
    files = previous.render(package, root, previous.VERSIONS[-1])
    manifest = json.loads(files[MANIFEST])
    config = json.loads(files["mcp.json"])
    manifest["version"] = version
    extension = manifest["extensions"]["ai.workbuddy"]
    desc = dict(zh="UG 版本与 API 查询、后台建模、前台检查和授权编辑",
                en="NX version and API lookup, background modeling, inspection and authorized editing")
    extension["display"]["description"] = desc
    manifest["description"] = desc["en"]
    descriptions = {
        "nxak2-api": dict(zh="查询本机 UG 版本与 NXOpen API", en="Local NX environment and NXOpen API lookup"),
        "nxak2-runtime": dict(zh="后台建模、前台检查与授权编辑",
                              en="Background modeling, inspection and authorized editing"),
    }
    descriptions["nxak2-background"] = dict(
        zh="UG 独立后台建模与任务管理", en="Independent NX modeling jobs and task management")
    extension["connectors"].append(dict(id=NAME + ".nxak2-background", name="nxak2-background",
                                        provider=NAME, displayName=dict(zh="NXAK V2 后台建模",
                                                                        en="NXAK V2 Background")))
    for connector in extension["connectors"]:
        connector["description"] = descriptions[connector["name"]]
    for role in wb.ROLES:
        item = config["mcpServers"]["nxak2-" + role]
        command = migration.launch_args(package, root, "nx_" + role, live=False, integrated=True)
        flags = FLAGS if role == "runtime" else []
        env = item["env"]
        require(command == ["-I", "-B", env["NXAK_V2_ENTRY"], "--root", env["NXAK_V2_ROOT"], *flags])
        env["NXAK_PLUGIN_VERSION"] = version
        # Use only constant options in the PowerShell expression. The three
        # machine-specific values always remain separate arguments.
        launch = "& $env:NXAK_V2_PYTHON -I -B $env:NXAK_V2_ENTRY --root $env:NXAK_V2_ROOT"
        item["args"][-1] = " ".join([launch, *flags]) + "; exit $LASTEXITCODE"
    background = deepcopy(config["mcpServers"]["nxak2-runtime"])
    background["env"]["NXAK_V2_ENTRY"] = str(wb.local(package / "v2/serve.py", True))
    background["args"][-1] = ("& $env:NXAK_V2_PYTHON -I -B $env:NXAK_V2_ENTRY background "
                              "--root $env:NXAK_V2_ROOT; exit $LASTEXITCODE")
    config["mcpServers"]["nxak2-background"] = background
    files[MANIFEST] = wb.encode(manifest)
    files["mcp.json"] = wb.encode(config)
    skill = wb.read(Path(__file__).resolve().with_name("workbuddy_full_modeling.md"))
    require(skill.decode("utf8").startswith("---") and b"nxak-v2-modeling" in skill)
    files[SKILL] = skill
    files["README.md"] = (
        f"# NX Agent Kit V2 • {version}\n\n"
        "仅供本机使用。包含本机安装路径，依赖 V2 07.60 引擎、Python 和指定 UG 安装，请勿上传。\n\n"
        "本次升级从两个只读工具扩展到 7 个 API 工具、40 个运行时工具和 7 个后台工具。"
        "在 WorkBuddy 核对 nxak2-api、nxak2-runtime 与 nxak2-background 后再启用。\n\n"
        "先通过 dev_environment 确认安装，再用 nx_toolbox 查看当前能力。"
        "后台建模使用独立进程和可用许可。前台操作需要匹配的会话与相应授权。"
        "不确定任务状态时查询原任务，避免重复提交。\n\n"
        "使用步骤见 skills/nxak-v2-modeling/SKILL.md。需要暂停时禁用本插件，保留 V1。\n"
    ).encode("utf8")
    return files


def verify(folder, files, *, installed=False):
    wb.local(folder)
    require(set(files) == PATHS)
    actual = set()
    for entry in folder.rglob("*"):
        wb.local(entry, not entry.is_dir())
        rel = entry.relative_to(folder)
        # WorkBuddy creates and removes per-process markers while using a cached plugin.
        # Never accept these in the source package or skip arbitrary subdirectories.
        if installed and rel.parts[0] == ".in_use":
            if len(rel.parts) == 1:
                require(entry.is_dir())
            else:
                require(len(rel.parts) == 2 and entry.is_file() and rel.name.isascii()
                        and rel.name.isdecimal() and entry.stat().st_size <= 4096)
            continue
        actual.add(rel.as_posix())
    require(actual == PATHS | FOLDERS)
    for name in PATHS:
        require(wb.read(folder / name) == files[name])


def build(dest, files):
    require(set(files) == PATHS)
    wb.local(dest.parent)
    dest.mkdir(mode=0o700)
    folder = dest / NAME
    folder.mkdir()
    archive = dest / (NAME + ".zip")
    with zipfile.ZipFile(archive, "x") as z:
        for name in sorted(PATHS):
            path = folder / name
            path.parent.mkdir(parents=True, exist_ok=True)
            wb.write(path, files[name])
            z.writestr(zipfile.ZipInfo(name), files[name])
    verify(folder, files)
    with zipfile.ZipFile(archive) as z:
        require(z.namelist() == sorted(PATHS) and all(z.read(k) == files[k] for k in PATHS))
    return hashlib.sha256(archive.read_bytes()).hexdigest()


def main():
    parser = argparse.ArgumentParser(allow_abbrev=False)
    for opt in ("package", "archive", "root", "out"):
        parser.add_argument("--" + opt, type=Path, required=True)
    args = parser.parse_args()
    checked_sources(args.package, args.archive)
    wb.local(args.out.parent)
    name = args.out.name
    require(name and name not in (".", "..") and ":" not in name
            and not name.endswith((" ", ".")) and not args.out.is_reserved())
    for base in (args.package, args.root, Path.home() / ".workbuddy"):
        require(not args.out.is_relative_to(base))
    files = render(args.package, args.root)
    args.out.mkdir(mode=0o700)
    sha = build(args.out / VERSION, files)
    report = dict(name=NAME, engine_sha256=ENGINE, plugin_sha256={VERSION: sha}, installed=False)
    wb.write(args.out / "bundles.json", wb.encode(report))
    print(json.dumps(report))


if __name__ == "__main__":
    main()
