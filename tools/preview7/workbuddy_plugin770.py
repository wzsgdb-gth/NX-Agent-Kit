"""Build a local four-connector WorkBuddy plugin. Never modify client settings."""
import argparse
import asyncio
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import workbuddy_plugin767 as previous
from workbuddy_plugin767 import NAME, MANIFEST, EXE, direct, wb, require, _check_pinned

VERSION = "0.7.75"
ENGINE = "1ee4b7da847f386914f1933dd5bb7eca4ab82c76c39c158da5cc9a7e099958ad"
SHAPES = ("box sphere cylinder cone shaft tube vpulley keyed_pulley flange plate "
          "array_plate extrude revolve arc_extrude compound parametric native_hub native_shaft native_sketch native_bearing native_pattern native_nodes native_edit").split()
LIVE = {"nxak_live_select", "nxak_live_connect", "nxak_live_release",
        "nxak_model_submit", "nxak_model_status", "nxak_model_result", "nxak_model_inspect"}


def render(package, root):
    files = previous.render(package, root)
    manifest = json.loads(files[MANIFEST])
    manifest["version"] = VERSION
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
    require(set(servers) == {c["name"] for c in ext["connectors"]})
    files[MANIFEST] = wb.encode(manifest)
    files["mcp.json"] = wb.encode(config)
    skill = direct.full.SKILL
    text = files[skill].decode().replace("拒绝减重孔和自动保存", "可选轴向减重孔，不自动保存")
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
    return files


async def probe(folder, files, root):
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client
    report = await direct.probe(folder, files, root, extra_runtime=previous.EXTRA, background_shapes=SHAPES)
    item = json.loads(files["mcp.json"])["mcpServers"]["nxak2-live"]
    server = StdioServerParameters(command=str(folder / EXE), args=item["args"], cwd=folder)
    async with stdio_client(server) as pipes, ClientSession(*pipes) as client:
        await client.initialize()
        tools = (await client.list_tools()).tools
        require(len(tools) == 7 and {t.name for t in tools} == LIVE)
        shape = next(t for t in tools if t.name == "nxak_model_submit").inputSchema
        require(shape["properties"]["shape"]["enum"] == SHAPES and "epoch" in shape["required"])
        report["counts"]["live"] = len(tools)
    direct.verify(folder, files)
    return report


if __name__ == "__main__":
    cli = argparse.ArgumentParser(allow_abbrev=False)
    for key in ("package", "archive", "root", "out"):
        cli.add_argument("--" + key, type=Path, required=True)
    args = cli.parse_args()
    _check_pinned(args.package, args.archive, ENGINE)
    for base in (args.package, args.root, Path.home() / ".workbuddy"):
        require(not args.out.is_relative_to(base))
    files = render(args.package, args.root)
    digest = direct.build(args.out, files)
    print(json.dumps(dict(version=VERSION, sha256=digest,
                          **asyncio.run(probe(args.out / NAME, files, args.root)))))
