"""Build local WorkBuddy plugins for v2.1.0. Never modify client settings."""
import argparse
import asyncio
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import workbuddy_plugin767 as previous
from workbuddy_plugin767 import NAME, MANIFEST, EXE, direct, wb, require, _check_pinned

# Legacy v2.0.0 helper defaults retained for historical contract comparisons.
VERSION = "0.7.75"
ENGINE = "1ee4b7da847f386914f1933dd5bb7eca4ab82c76c39c158da5cc9a7e099958ad"
SHAPES = ("box sphere cylinder cone shaft tube vpulley keyed_pulley flange plate "
          "array_plate extrude revolve arc_extrude compound parametric native_hub native_shaft native_sketch native_bearing native_pattern native_nodes native_edit").split()
LIVE = {"nxak_live_select", "nxak_live_connect", "nxak_live_release",
        "nxak_model_submit", "nxak_model_status", "nxak_model_result", "nxak_model_inspect"}


CANDIDATE_VERSION = "0.7.76"
# Set only after reviewing the complete, frozen engine. Never take a hash
# from argv, environment, the supplied archive or a sibling checksum file.
# Historical rehearsal only (1e0c5cd, engine e5b4bb5, 28 shapes / 3 guide tools):
# c132e6878b85a652f4ee21d0b055de54a61073555b1b0774cd70b91252e0d979
CANDIDATE_ENGINE = "434835d9bbd7b332b140e95e02bdf3ec3f648b4fc5fcf733a04f23f81367d539"
CANDIDATE_SHAPES = SHAPES + ["surface_patch", "face_offset", "heal_hole", "surface_thicken", "surface_trim", "surface_sew"]
GUIDE = ("nxak_journal_review", "nxak_plan_program", "nxak_check_surface", "nxak_operation_info")
SKILL_SECTION = "## 0.7.76 候选插件"


def checked_sources(package, archive, *, candidate=False):
    if not candidate:
        return _check_pinned(package, archive, ENGINE)
    import re
    import zipfile
    if (not isinstance(CANDIDATE_ENGINE, str) or not re.fullmatch("[0-9a-f]{64}", CANDIDATE_ENGINE)
            or CANDIDATE_ENGINE == ENGINE):
        raise ValueError("0.7.76 needs its own reviewed engine pin")
    _check_pinned(package, archive, CANDIDATE_ENGINE)
    with zipfile.ZipFile(archive) as z:
        files = set(z.namelist())
        required = {"v2/" + name + ".py" for name in (
            "reference776", "uf_index776", "py_index776", "program776", "journal_mcp776",
            "journal_review776", "journal_policy776", "surface_tools776", "surface776",
            "bridge_sheet776", "ruled_sheet776", "coons_sheet776", "revolve_sheet776", "trim776", "thicken776",
            "direct_edit776", "delete_face776", "operation_info776", "sew776", "sew_plan776",
            "continuity776", "compound69", "runtime774", "solid_ops", "journal_compile776",
            "csharp_compile776", "journal_isolation776")}
        require(required <= files)


def _guide(package, root):
    # API already owns dev_api_examples and dev_api_errors.
    args = ["-I", "-B", str(wb.local(package / "v2/serve.py", True)),
            "guide", "--root", str(wb.local(root))]
    for name in GUIDE:
        args.extend(["--only", name])
    return dict(type="stdio", command="./" + EXE, cwd="${PLUGIN_ROOT}", args=args, env={})


def render(package, root, *, candidate=False):
    files = previous.render(package, root)
    manifest = json.loads(files[MANIFEST])
    version = CANDIDATE_VERSION if candidate else VERSION
    manifest["version"] = version
    ext = manifest["extensions"]["ai.workbuddy"]
    desc = dict(zh="UG 多版本选择、只读桥连接、后台建模与前台审阅",
                en="NX session selection, read-only bridge, background modeling and reviewed edits")
    manifest["description"] = desc["en"]
    ext["display"]["description"] = desc
    ext["connectors"].append(dict(id=NAME + ".nxak2-live", name="nxak2-live", provider=NAME,
        displayName=dict(zh="NXAK V2 多版本", en="NXAK V2 Live"),
        description=dict(zh="选择本机 UG 会话、核验只读授权并按版本新建后台任务",
                         en="Select NX, verify a read-only grant and submit isolated jobs")))
    config = json.loads(files["mcp.json"])
    servers = config["mcpServers"]
    jobs = str(wb.local(package.parent / "background-home"))
    live = str(wb.local(package / "v2/live_agent68.py", True))
    servers["nxak2-background"].update(env={})
    servers["nxak2-background"]["args"].extend(["--jobs-home", jobs])
    servers["nxak2-live"] = dict(type="stdio", command="./" + EXE, cwd="${PLUGIN_ROOT}",
        args=["-I", "-B", live, "--models", "--jobs-home", jobs, "--loader",
              "--store", str(package.parent / "bridge-cache")], env={})
    if candidate:
        servers["nxak2-guide"] = _guide(package, root)
        ext["connectors"].append(dict(id=NAME + ".nxak2-guide", name="nxak2-guide", provider=NAME,
            displayName=dict(zh="NXAK V2 规划", en="NXAK V2 Planning"),
            description=dict(zh="静态建模规划、程序审阅和曲面预检，不执行建模",
                             en="Static planning, Journal review and surface checks without modeling")))
    require(set(servers) == {c["name"] for c in ext["connectors"]})
    files[MANIFEST] = wb.encode(manifest)
    files["mcp.json"] = wb.encode(config)
    skill = direct.full.SKILL
    text = files[skill].decode()
    begin, marker, rest = text.partition(SKILL_SECTION)
    if marker:
        extra, end, tail = rest.partition("<!-- end-candidate776 -->")
        require(end)
        text = begin + ("## 0.7.76 正式版插件" + extra if candidate else "") + tail.partition("\n")[2]
    elif candidate:
        raise ValueError("missing 0.7.76 plugin skill")
    text = text.replace("拒绝减重孔和自动保存", "可选轴向减重孔，不自动保存")
    text = text.replace("用户指定的版本不同则停止。", "版本不符时停止使用固定入口，独立新件可按下文选择已运行的版本。")
    text = text.replace("新建独立零件优先用 nxak2-background。", "默认版本的新建独立零件优先用 nxak2-background。")
    files[skill] = (text + """
## 指定运行中的 UG 版本

- 在 nxak2-live 上调用 nxak_live_select。多个窗口需核对版本、PID 后明确选择。保留 epoch，切换后旧值失效。
- 只读检查用 nxak_live_connect(epoch)。若 prepared，提示用户在选中窗口用 Alt+F8 运行 journal 并核对授权，限五分钟一次。本人确认后用相同 epoch 再核验。检查结束先用 nxak_live_release 释放，再切换。只读授权不用于写操作。
- 用户明确要求独立新件且 model_ready 为真，核对所选版本后用 nxak_model_submit 提交一次，传 epoch、shape 和参数。后台不需要先加载前台桥。为每次明确的建模请求指定稳定的 request_id，重连后查原任务。跟踪 nxak_model_status、nxak_model_result，必要时用 nxak_model_inspect 按原版本重开副本。服务重启后用 nxak_model_status 按 request_id 或 task_id 查询，结果不明禁止重提。
- keyed_pulley 支持键槽轮及可选 X 向减重孔。array_plate 使用 l、w、h、rows、cols、pitch_x、pitch_y、hole_d、chamfer，可选 corner_r。确认尺寸，勿推测设计值。
- native_nodes 使用原生阵列和镜像，native_pattern 使用公式驱动孔位。两者均为六孔板。参见 v2/examples/native-parts703.json。
- native_edit 仅处理已完成且校验匹配的原生模型，按 v2/NATIVE703.md 提供原任务、摘要、类型、基础尺寸与改动。重新打开新任务副本核对尺寸，不覆盖原件。
- native_shaft 新建三段空心轴。按 v2/examples/native-shaft.json 提供递减直径、段长、通孔与底部沉孔，支持 UG 原生表达式。
- native_hub 新建可直接在 UG 表达式中调整的凸台轮毂。参数 od、plate、hub、rise、bore 均为毫米，详见 v2/NATIVE702.md。
- parametric 支持独立新件的参数变型。先读 v2/PARAMETRIC.md。仅改模板变量，核对约束和理论体积。每个新尺寸单独确认，不覆盖原件。
- compound 用于新建组合实体。先校验 steps 和独立计算的 expected_mm3，操作见引擎目录 v2/COMPOUND.md。禁止不确定时重提。
- 前台写入仍使用绑定版本的 nxak2-runtime 和 V2 Journal。切换只读目标不会迁移待审操作。
""").encode()
    files["README.md"] = (f"# NX Agent Kit V2 • {VERSION}\n\n"
        "本机专用插件，含绝对路径，请勿上传。固定入口 nxak2-api、nxak2-runtime、nxak2-background "
        "及动态入口 nxak2-live 离线工具数为 7、45、7、7。详细步骤见 skills/nxak-v2-modeling/SKILL.md。\n").encode()
    if candidate:
        files["README.md"] = (f"# NX Agent Kit V2 • {version} 正式版插件\n\n"
            "含本机路径，请勿上传。日常新建零件建议优先使用后台建模。nxak2-api、nxak2-runtime、nxak2-background、nxak2-live、"
            "nxak2-guide 的工具数为 7、45、7、7、4。预检不代表已建模或已实机验证。"
            "使用说明见 skills/nxak-v2-modeling/SKILL.md。\n").encode()
    return files


def _candidate_menus(root):
    # Keep the stable plugin's checker and schema constants unchanged.
    from copy import deepcopy
    import workbuddy_full_smoke as checker
    from core_migration import read_catalog
    import runtime774
    menus, digest = checker.menus()
    menus = deepcopy(menus)
    catalog, current = read_catalog(checker.HERE.parents[1] / "docs/tools.json")
    require(current == digest and not set(previous.EXTRA).intersection(menus["runtime"]))
    menus["runtime"].update({k: catalog[k] for k in previous.EXTRA})
    api = menus["api"]
    api["dev_api_search"]["properties"]["kind"] = dict(type="string", default="all")
    api["dev_api_detail"]["properties"]["compare_version"] = dict(type="string", default="")
    bg = menus["background"]
    submit = bg["nx_background_submit"]["properties"]
    available = runtime774.select(root)["supported_shapes"]
    if available and "*" not in available:
        require(set(available) <= set(CANDIDATE_SHAPES))
        submit["shape"]["enum"] = available
    else:
        submit["shape"]["enum"] = list(CANDIDATE_SHAPES)
    submit["program_digest"] = dict(type="string", default="")
    inspect = bg["nx_background_inspect"]["properties"]
    obj = dict(type="object", additionalProperties=True)
    for name in ("section", "section_expected", "section_matrix", "projection"):
        spec = dict(type="array", items=obj) if name in ("section_matrix","projection") else obj
        inspect[name] = dict(anyOf=[spec, dict(type="null")], default=None)
    text = dict(type="string")
    menus["guide"] = {
        "nxak_operation_info": dict(type="object", properties=dict(operation=dict(type="string", default=""))),
        "nxak_plan_program": dict(type="object", required=["source"], properties=dict(source=text)),
        "nxak_journal_review": dict(type="object", required=["language", "source"], properties=dict(
            language=text, source=text, python_version=dict(type="string", default=""),
            compile_check=dict(type="boolean", default=False))),
        "nxak_check_surface": dict(type="object", required=["params"], properties=dict(params=obj)),
    }
    return menus, digest


async def _probe_candidate(folder, files, root):
    import os
    from tempfile import TemporaryDirectory
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client
    import workbuddy_full_smoke as checker
    from verify_workbuddy import call
    direct.verify(folder, files)
    sys.path.insert(1, str(Path(__file__).resolve().parents[2] / "v2"))
    menus, digest = _candidate_menus(root)
    servers = json.loads(files["mcp.json"])["mcpServers"]
    require(set(servers) == {"nxak2-" + k for k in (*menus, "live")})

    async def one(role):
        item = servers["nxak2-" + role]
        require(item["command"] == "./" + EXE and item["env"] == {})
        with TemporaryDirectory() as tmp, open(os.devnull, "w") as log:
            home = Path(tmp).resolve()
            env = dict.fromkeys(("HOME", "USERPROFILE", "TEMP", "TMP", "APPDATA",
                                 "LOCALAPPDATA", "UGII_USER_PROFILE_DIR"), str(home))
            env.update(HOMEDRIVE=home.drive, HOMEPATH=str(home)[len(home.drive):])
            params = StdioServerParameters(command=str(folder / EXE), args=item["args"], env=env, cwd=folder)
            async with asyncio.timeout(45), stdio_client(params, errlog=log) as pipes:
                async with ClientSession(*pipes) as client:
                    await client.initialize()
                    count = await checker.inspect_session(client, role, root, home, menus[role])
                    if role == "guide":
                        info = await call(client, "nxak_operation_info", operation="profile_hole")
                        require(info["operation"] == "profile_hole" and info["scope"] == "compound_fields"
                                and "diameter" in info["required"] and info["synthetic_example"] is True
                                and info["execution_verified"] is False and info["submitted"] is False
                                and info["model_modified"] is False)
                        plan = await call(client, "nxak_plan_program", source=(
                            "emit('box',l=40,w=30,h=10)\n"
                            "emit('hole',x=8,y=8,d=4,top=10,depth=10,through=True)\n"
                            "expect(40*30*10-pi*2**2*10)"))
                        require(plan["source_executed"] is False and plan["submitted"] is False
                                and plan["nx_started"] is False and plan["step_count"] == 2)
                        sheet = await call(client, "nxak_check_surface", params={"ruled": {"curves": [
                            {"degree": 1, "poles": [[0,0,0], [10,0,0]]},
                            {"degree": 1, "poles": [[0,0,5], [10,0,5]]}]}})
                        require(sheet["submitted"] is False and sheet["regular_at_samples"] is True
                                and sheet["submit_arguments"]["shape"] == "surface_patch")
                    return count

    counts = dict(zip(menus, await asyncio.gather(*(one(k) for k in menus))))
    require(counts == {"api": 7, "runtime": 45, "background": 7, "guide": 4})
    return dict(counts=counts, catalog_sha256=digest, client_verified=False)


def _check_live(tools, candidate):
    require(len(tools) == 7 and {t.name for t in tools} == LIVE)
    shape = next(t for t in tools if t.name == "nxak_model_submit").inputSchema
    shapes = CANDIDATE_SHAPES if candidate else SHAPES
    require(shape["properties"]["shape"]["enum"] == shapes and "epoch" in shape["required"])
    if candidate:
        from migration_schema import compare
        actual = next(t for t in tools if t.name == "nxak_model_inspect").inputSchema
        section = dict(anyOf=[dict(type="object", additionalProperties=True), dict(type="null")],
                       default=None)
        expected = dict(type="object", required=["task_id"], properties=dict(
            task_id=dict(type="string"), survey=dict(type="boolean", default=False), section=section))
        require(compare(expected, actual)["equal"])


async def probe(folder, files, root, *, candidate=False):
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client
    require(json.loads(files[MANIFEST])["version"] == (CANDIDATE_VERSION if candidate else VERSION))
    if candidate:
        report = await _probe_candidate(folder, files, root)
    else:
        report = await direct.probe(folder, files, root, extra_runtime=previous.EXTRA, background_shapes=SHAPES)
    item = json.loads(files["mcp.json"])["mcpServers"]["nxak2-live"]
    server = StdioServerParameters(command=str(folder / EXE), args=item["args"], cwd=folder)
    async with stdio_client(server) as pipes, ClientSession(*pipes) as client:
        await client.initialize()
        page = await client.list_tools()
        require(page.nextCursor is None)
        tools = page.tools
        _check_live(tools, candidate)
        report["counts"]["live"] = len(tools)
    direct.verify(folder, files)
    return report


def main(argv=None):
    cli = argparse.ArgumentParser(allow_abbrev=False)
    for key in ("package", "archive", "root", "out"):
        cli.add_argument("--" + key, type=Path, required=True)
    # Accept old preview invocations. Both CLI forms require the same reviewed 0.7.76 pin.
    cli.add_argument("--candidate776", action="store_true", help=argparse.SUPPRESS)
    args = cli.parse_args(argv)
    checked_sources(args.package, args.archive, candidate=True)
    for base in (args.package, args.root, Path.home() / ".workbuddy"):
        require(not args.out.is_relative_to(base))
    files = render(args.package, args.root, candidate=True)
    digest = direct.build(args.out, files)
    print(json.dumps(dict(version=json.loads(files[MANIFEST])["version"], sha256=digest,
                          **asyncio.run(probe(args.out / NAME, files, args.root, candidate=True)))))


if __name__ == "__main__":
    main()
