"""Build the local 0.7.67 WorkBuddy plugin and probe its three isolated stdio sessions."""
import argparse
import asyncio
import json
from pathlib import Path
import sys

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parent))

import workbuddy_python_plugin as direct
from workbuddy_release_plugin import _check_pinned, require, wb, NAME
from workbuddy_python_plugin import EXE, MANIFEST, build, verify

VERSION = "0.7.67"
ENGINE = "55c1b182ec2ebe32b77f23e60675e55dcac5e261b11eb119c3305a90d000f100"
EXTRA = ("nx_sketch_add_constraint", "nx_sketch_add_dimension", "nx_legacy_extrude",
         "nx_legacy_revolve", "nx_vpulley")
FLAGS = [*direct.full.FLAGS, "--legacy-model", "--constraints"]


def checked_sources(package, archive):
    _check_pinned(package, archive, ENGINE)


def render(package, root):
    for module in ("workbuddy_profile663", "workbuddy_pulley663", "workbuddy_shell663",
                   "sketch_constraints66", "workbuddy_cut66", "workbuddy_surface66"):
        wb.local(package / "v2" / (module + ".py"), True)
    files = direct.render(package, root)
    manifest = json.loads(files[MANIFEST])
    manifest["version"] = VERSION
    files[MANIFEST] = wb.encode(manifest)
    config = json.loads(files["mcp.json"])
    args = config["mcpServers"]["nxak2-runtime"]["args"]
    require(args[5:] == direct.full.FLAGS)
    args[5:] = FLAGS
    files["mcp.json"] = wb.encode(config)
    files[direct.full.SKILL] += """
## 受审阅建模

- 在绑定的毫米测试件中用 nxak2-runtime 的 nx_legacy_extrude 单向拉伸 XY 多边形，或用 nx_legacy_revolve 绕指定平面内轴旋转凸轮廓。限空件新建。
- 带轮需要轮毂、轴孔和键槽时用 nx_vpulley，拒绝减重孔和自动保存。nxak2-background 的 vpulley 只能生成毛坯。
- 本地草图用 nx_sketch_add_constraint 和 nx_sketch_add_dimension 驱动几何。每步使用最新引用，未生成 UG 原生尺寸。
- 连接匹配的 V2 Journal 后刷新工具目录。nx_legacy_shell 只对最新 nx_list_bodies 引用的长方体单面向内抽壳。nx_pattern 仅支持整圆或直线阵列竖直通孔切削。nx_loft 只支持圆截面，nx_thicken 只加厚唯一完整片体。
- 每次提交后查询同一个 task_id，确认审阅结果再继续。只撤销绑定的当前预览。禁止按次数撤销用户操作。
""".encode("utf8")
    files["README.md"] = (f"# NX Agent Kit V2 • {VERSION}\n\n"
                          "本地直连插件依赖 V2 07.66 rc5、Python 及指定 UG 安装。含本机路径，请勿上传。\n\n"
                          "检查 nxak2-api、nxak2-runtime 和 nxak2-background，离线预期分别有 7、45 和 7 项。"
                          "前台编辑需要匹配的工作件、会话和相应授权。请先用 dev_environment 核对版本并用 nx_toolbox 查看可用工具。\n\n"
                          "操作范围和后台任务目录见 skills/nxak-v2-modeling/SKILL.md。"
                          "安装路径改变后需重新生成插件。保留旧版回退包。\n").encode("utf8")
    return files


async def probe(folder, files, root, installed=False):
    require(json.loads(files[MANIFEST])["version"] == VERSION)
    return await direct.probe(folder, files, root, installed, extra_runtime=EXTRA)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(allow_abbrev=False)
    for key in ("package", "archive", "root", "out"):
        parser.add_argument("--" + key, type=Path, required=True)
    a = parser.parse_args()
    checked_sources(a.package, a.archive)
    for base in (a.package, a.root, Path.home() / ".workbuddy"):
        require(not a.out.is_relative_to(base))
    files = render(a.package, a.root)
    sha = build(a.out, files)
    print(json.dumps(dict(version=VERSION, sha256=sha, **asyncio.run(probe(a.out / NAME, files, a.root)))))
