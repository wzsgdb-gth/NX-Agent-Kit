<h1 align="center">NX-Agent-Kit · AI 驱动 UG 建模</h1>

<p align="center"><strong>用自然语言和工程图，在 Siemens NX 里生成可编辑的 PRT 零件。</strong></p>

<p align="center">
  <a href="#一键安装提示词"><strong>复制一键安装提示词</strong></a>　·　
  <a href="https://github.com/wzsgdb-gth/NX-Agent-Kit/releases/download/v2.1.1/NX-Agent-Kit-v2.1.1.zip"><strong>下载 Windows 版 v2.1.1</strong></a>　·　
  <a href="#第一次使用">手动安装</a>　·　
  <a href="README.en.md"><strong>English</strong></a> · <a href="README.en.md#capabilities">Capabilities</a>
</p>

[![AI 操作 UG 建模演示。根据尺寸拉伸、打孔、重开核对偏孔并另建修正件](docs/showcase/nx-drawing-to-prt.gif)](docs/NX-MODELING-EXAMPLES.md)

**体积正确，孔位却偏了 1.118 mm。** 这段英文动画根据两版 UG 的实测记录重绘，展示如何发现并修正刻意设置的偏孔。[查看英文案例、提示词及实测值](docs/NX-MODELING-EXAMPLES.md) · [三槽圆盘剖面检查](docs/NX-MODELING-EXAMPLES.md#02--three-slot-disc-with-stepped-undercuts)

| 三槽圆盘 | 双孔变截面曲面件 | 双面放射筋盘体 |
| :---: | :---: | :---: |
| [![UG 三槽圆盘，中心孔与三组阶梯槽](docs/showcase/three-slot-disc.png)](docs/showcase/nx-three-slot-disc.png) | [![双孔曲面件的金色控制网预览](docs/showcase/twin-opening.png)](docs/showcase/nx-twin-opening.png) | [![CNC 练习件的外圈齿形与中心凸台](docs/showcase/radial-ring.png)](docs/showcase/radial-ribs.png) |
| [在 NX 中查看特征树](docs/showcase/nx-three-slot-disc.png) | [对照 NX 曲面分片](docs/showcase/nx-twin-opening.png) | [翻看另一面的筋板](docs/showcase/radial-ribs.png) |

NX-Agent-Kit 是连接 **Codex、WorkBuddy 与 Siemens NX（UG）** 的本地 MCP 工具包。你可以让 AI 读机械工程图、列出尺寸疑点，确认方案后再通过 NXOpen 后台建模，保存并重开 PRT 核对几何。需要看操作过程时，可以在 UG 前台确认并分步执行。

**哪些功能需要自己添加？** 标准版提供 AI 接入框架和零件建模工具。要从 PRT 生成 CNC 刀路和机床 NC 程序，请自行接入适配的 CAM 工具、刀具库和机床后处理器。你可以用 Skill 定义工艺流程，用 MCP 连接专业工具。[查看扩展方法](docs/EXTERNAL-SKILLS.md)

**第一次试用，可以这样说**

> 按这张图在 UG 里建一个三槽圆盘。先核对外径、中心孔和三组槽的夹角。看不清的尺寸列出来，等我确认后再后台建模。保存后重开 PRT，报告实测值和文件位置。

**运行条件**　Windows x64、本机 UG 及可用许可、Python 3.12。已在 NX 1872.1500 与 Designcenter 2612.1700 上验证部分案例。[实测范围](#实测范围) · [版本适配](v2/RUNTIME774.md) · [MCP 安装排障](docs/V2-STANDARD-0773.md) · [使用许可](#许可与来源)

> [!TIP]
> **WorkBuddy 用户优先选后台建模。** 实测通过实时桥在 UG 前台分步操作较慢。日常新建零件可先在后台生成 PRT，再用 UG 打开检查。

<details>
<summary><strong>展开看 NX 实机截图、建模步骤与已知限制</strong></summary>

### 三槽圆盘 · 从尺寸到特征树

![NX 原生特征树中的圆柱、拉伸、合并与减去操作](docs/showcase/nx-three-slot-disc.png)

这个练习件的外径为 80 mm，厚 20 mm，中心孔直径 18 mm，三组槽间隔 120°。左侧特征树展示了拉伸和布尔运算。重开后除了测量尺寸，还可以用指定截面检查孔位偏移。即使体积相同，孔中心也可能不同。

### 双孔变截面曲面件 · 从预览到 UG

![NX 1872 打开的双孔变截面曲面件，显示曲面边界](docs/showcase/nx-twin-opening.png)

上方金色效果图来自曲面控制网，这里是 NX 中的实际曲面分片。复杂曲面仍需检查接缝与局部轮廓。

### 双面放射筋盘体 · 同一零件的两面

| 放射筋与定位柱 | 外圈齿形与内台阶 |
| :---: | :---: |
| ![放射筋盘体的筋板面](docs/showcase/radial-ribs.png) | ![放射筋盘体的齿圈面](docs/showcase/radial-ring.png) |

这件 CNC 练习件仅完成部分核验。原图中的外圈齿形、背面分瓣和局部台阶标注较模糊，不能据此直接加工。

### 卡丁车造型件 · 前台分步建模

![UG 前台建模的卡丁车造型件与特征历史](docs/showcase/kart-nx.png)

车身、轮毂与开孔由多个特征构成。座舱局部采用估算尺寸，M30 螺纹简化为光孔。加工前需人工复核尺寸、螺纹和公差。

</details>

## 一键安装提示词

**v2.1.1 安装引导**　安装时会介绍标准版能做的图纸审阅、参数预检和后台建模，并说明如何自行接入 CNC 刀路、后处理和 NC 输出工具。建模引擎沿用 0.7.76。

复制整段发给能操作本机的 Agent。已下载时可指定 ZIP 和同批校验文件所在目录。选择 UG 版本、信任连接器或刷新客户端时，可能需要你配合。

~~~text
请在 Windows x64 为当前 Agent 安装 NX-Agent-Kit v2.1.1 正式版（内部版本 0.7.76），使用标准配置。
若我指定了本地包或目录，只用其中的 NX-Agent-Kit-v2.1.1.zip 和同批可信 SHA256SUMS.txt。
找不到指定的包、候选不唯一或缺校验文件时停下向我确认。
仅当我未指定本地包时，从 https://github.com/wzsgdb-gth/NX-Agent-Kit/releases/tag/v2.1.1
下载 NX-Agent-Kit-v2.1.1.zip 和 SHA256SUMS.txt。
按 ZIP 完整文件名查找唯一校验项，用 Get-FileHash -Algorithm SHA256 核对，不匹配就停止。
完整解压到新的固定、个人专用、可写英文目录，保留旧版、配置和历史任务。
在含 01-安装V2.cmd 的根目录读 00-使用说明.txt 和 docs/V2-STANDARD-0773.md，
核对说明首行的正式版 v2.1.1 和内部版本 0.7.76，任一不符就停止。
审阅脚本，检查 Python 3.12、py 启动器、Tcl/Tk 和依赖源。检查通过后依次运行以下命令。
.\01-安装V2.cmd --no-pause
.\v2\.venv\Scripts\python.exe -I -B .\v2\auto_setup69.py --standard
若 status 为 ambiguous，让我选 UG，再给第二条命令加 --root "所选安装目录"。
未找到 UG 或自检失败就停止。核对 selected_root 和 build，仅当 status 为 staged 或
verified 且 verification.ok 为 true 时，备份客户端配置，按 profile 指向的 nxak-profile.json
合并服务，保留其他条目。同名冲突或已有其他后台入口先问我，勿同时启用两版。
无法导入或需刷新时告诉我具体步骤。在新会话确认 nxak2_background 的
nx_background_submit 有 shape、params、drawing_json 和 plan_digest。核对 nxak2_drawing 的
nxak_drawing_review 有 image_base64、batch_repair、outline_crops 和 projection_scan，
反查 nx_background_inspect 有 survey 和 projection。若缺参数，先核对新会话实际加载的服务和路径，不提交旧任务。
用 nxak2_adapt 的 dev_discover_nx 传入 {"shape":"box"}，报告 requested_runtime 的 channel、reason 和 next_action。
用 nxak2_preflight773 的 nxak_check_model 传入
{"shape":"box","params":{"length":20,"width":12,"height":5}}。
预期 expected_mm3 为 1200。若当前客户端为 Codex 且项目目录已明确，将同版 v2/skills/nxak-modeling
复制到该项目 .agents/skills/nxak-modeling，已有不同内容时先停止并报告。核对新会话可发现 nxak-modeling。
报告包版本、服务数、工具数，分列自检、客户端实测和未验证项。
最后用两三句话介绍本机可用的功能和需要自己添加的功能。说明核心框架和标准建模工具的范围，
区分参数预检与 UG 实际建模。CNC 刀路、后处理和 NC 输出需自行接入 CAM 工具，
可用 Skill 定义流程、用 MCP 连接工具。指向 docs/EXTERNAL-SKILLS.md，不自动安装扩展。
不要启动 UG、修改 UG 内置 Python 或许可、提交任务、启用旧兼容包或运行 V1 安装脚本。
~~~

## 第一次使用

[v2.1.1 校验文件 SHA256SUMS.txt](https://github.com/wzsgdb-gth/NX-Agent-Kit/releases/download/v2.1.1/SHA256SUMS.txt) · [回退到 v2.1.0](https://github.com/wzsgdb-gth/NX-Agent-Kit/releases/tag/v2.1.0)

准备 Windows x64、Python 3.12（含 Tcl/Tk 和 py 启动器）、Python 依赖源和支持本机 stdio MCP 的客户端。实际建模需要已安装的 UG 和有效许可。

1. **下载与解压**　核对 `NX-Agent-Kit-v2.1.1.zip` 的 SHA-256，匹配后完整解压到新的个人专用可写英文目录，例如 `D:\NXAK\v2.1.1`。保留旧目录、客户端配置和零件备份。
2. **生成配置**　双击 **01-安装V2.cmd**，依赖自检完成后按 **Y** 生成标准版配置。多版本共存时按编号选 UG。按 **C** 选精简版，**P** 自选扩展，**N** 仅安装依赖。
3. **接入客户端**　核对 Selected UG 和 Profile，备份后合并 nxak-profile.json 中的服务并新建会话。初次生成的 nxak-capabilities.json 记录本地检测结果。用上方提示词末尾的预检确认客户端能调用工具。
4. **调整与排障**　运行 **02-检查V2.cmd** 复查环境。打开 v2/Start-V2.cmd，选 8 重新生成标准配置，选 3 自选扩展，选 6 可在无 UG 时离线预览。

**选装扩展**　实体与布尔运算选 solids，参数与曲面选 features，草图与拉伸选 sketch，几何检查选 inspect。标准包内的[建模 Skill](v2/skills/nxak-modeling/SKILL.md)可手动导入或交给 Agent 阅读。也可浏览[社区扩展目录](community/README.md)、[可选 Skill 与知识库](docs/EXTERNAL-SKILLS.md)及[插件隔离范围](v2/PLUGINS.md)。

**保留任务目录**　用户主目录含非 ASCII 字符时，标准版和精简版采用安装目录下的 .local 存储后台任务。不同客户端接续同一任务需指向同一任务目录。升级时不要删除旧目录，旧任务不会自动迁移。

**可选功能**　基础建模无需 Git、GitHub CLI 或社区插件。纯计算 MCP 在 Windows 上由独立宿主隔离，无法创建沙箱时停止启动。完成本机测试并启用适配后，可双击 **03-社区投稿.cmd**。仅分享配置无需 GitHub CLI。公开源码需安装 Git 和 [GitHub CLI](https://cli.github.com/)，完成 gh auth login，预览后再次输入仓库全名确认。投稿不会自动安装或合并代码。

## 选用建模方式

- **图纸前台建模**　标准版已含[图纸服务](v2/DRAWING771.md)，前台执行仍需加载对应 Journal。视觉 Agent 读图，提交前检查尺寸链、孔位和材料冲突。UG 内确认后只新建未保存件。可识别的失败在撤销核验后允许等价重试，每步一次、每件最多三次。状态不明时停止并人工复核。
- **参数化与后台任务**　见[改尺寸](v2/PARAMETRIC.md)、[原生特征](v2/NATIVE702.md)、[约束、阵列和副本编辑](v2/NATIVE703.md)。按目标版本保存和复查。不要将支持的特征示例等同于任意图纸自动转换。
- **可选组件**　[WorkBuddy 插件](docs/V2-WORKBUDDY.md)和[插件宿主](v2/PLUGINS.md)单独配置。精简配置与 WorkBuddy 插件均不自动注册图纸服务。另见[核心范围](docs/CORE-INDEPENDENCE-0769.md)。

> 本仓库采用分组件许可。当前主线的[清单内源码](LICENSE-SCOPE.json)适用[个人与小规模使用许可](LICENSE-PERSONAL.md)。旧版 Beta 1 仍按发布时的许可使用。

## 建模能力与检查方法

**v2.1.0 新增**　重开零件后，Agent 可用截面核对孔中心偏移，并分别检查双耳支架两侧孔壁。即使体积符合预期，也能在已声明的截面上发现偏孔。确认修正方案后另建任务，保留原件。

**运行环境诊断与 C# 后台建模**　 Agent 可按零件类型检查 UG 内置 Python 和 NXOpen .NET 组件。后台共提供 29 种配方，其中 C# 通道覆盖 23 种，包含参数化草图、镜像、阵列和已验证零件的副本修改。NX 12.0.2.9 尚未完成实机验证，详见[低版本适配说明](v2/RUNTIME774.md)。

**图纸建模案例 · 三孔板**　在 NX 1872.1500 上，Codex 通过项目级建模 Skill 和标准服务审阅单张 PNG，按已核对的计划在后台生成零件。重开后，图纸声明和三视图核对通过，体积约为 38,243.92 mm³。这个案例验证了从审阅到反查的流程，独立读图测试见下方实测范围。

- **从图纸到后台 PRT**　视觉 Agent 从原图独立读出尺寸和三视图，审阅通过后可按授权提交支持的计划。可处理部分斜孔、斜切和球窝。C# 组合建模另支持空间拉伸、圆弧轮廓和用 4×4 控制高度定义的 Bézier 曲面。
- **核对与纠错**　可重开副本核对声明的孔位和几何。原 PNG 三视图外轮廓需单独裁图比对。限符合条件的通孔或多边形轮廓，用户审批后可重建一次，保留原件。螺纹、公差和未标明的结构仍需人工核对。见[图纸流程与限制](v2/DRAWING771.md)。

**默认推荐标准版。** 在具备本地文档和后台运行器的测试环境中，标准配置提供 8 个服务、44 个工具（随环境而异），包含内存草图、参数预检和图纸服务。可[按需选装建模扩展](docs/V2-STANDARD-0773.md)或查看 [V1 兼容范围](docs/V2-AUDIT-0773.md)。

## 用一块测试件验证

标准配置使用 nxak2_background，WorkBuddy 原生插件使用 nxak2-background。先确认 nx_background_submit 同时声明 shape 和 params。如果只看到长宽高，请检查是否误用了旧版兼容入口。

> 只用刚核对的 V2 后台服务提交一次 20 × 12 × 5 mm 的长方体建模任务。记下任务号，用同一服务查询状态和结果，报告体积、文件相对路径和完整性。若状态不明，停止并保留任务号，不要重新提交。

预期体积为 **1,200 mm³**。确认任务完成和文件摘要匹配后，再用 NX 重开 PRT 核对实体与尺寸。需要操作前台工作件时，请先在可丢弃的毫米制测试件中连接相应的 V2 Journal，核对版本、工作件与授权范围。

## 实测范围

| 范围 | 已验证的内容与限制 |
|---|---|
| 版本选择 | 同一台 Windows 电脑实测 NX 1872.1500 与 Designcenter 2612.1700。选择会绑定安装标识。切换前台窗口不会自动改绑。 |
| 只读桥 | NX 1872.1500 与 Designcenter 2612.1700 均已实测授权后的只读连接。前台写入需另行审阅和授权。 |
| 圆角 | NX 1872 和 Designcenter 2612 已验证单条直凸棱 R6 到 R2 变半径圆角及部分面圆角。复杂交汇处仍需人工复核。 |
| 后续独立盲测 | 计划另取 50 件陌生工程图，当前完成 0/50。下方历史测试不计入这组样本。 |
| 历史图纸盲测 | 仅在 NX 1872.1500 上使用冻结引擎。预先封存 20 张 PNG、答案和验收规则，读图 Agent 只看题图，先交计划再对答案。常规题 10/10、复杂题 10/10 首次通过，均未纠错。结果只适用于这组题，无法据此估算现场图纸成功率或纠错成功率。 |
| 改参复查 | 上述 20 件均保存并重开核验。每件另取副本，将一个参数增加 0.2 mm，保存后用独立进程重开确认变化，原件摘要不变。 |
| 零件建模 | 两个版本均在隔离进程中测试多边形拉伸、旋转管件、单面开口长方体抽壳、七槽带轮与冲突回滚。测试包括 PRT 保存、重开和 STEP 导出。 |
| 工具范围 | keyed_pulley 支持键槽和可选轴向减重孔，array_plate 支持阵列倒角孔板，vpulley 仍生成毛坯。前台写入仍需单独审阅。 |
| 客户端 | 在 NX 1872 上，Codex 通过标准版后台创建三孔板，WorkBuddy 用同一任务号读取结果，体积和文件摘要一致。旧接口的输入匹配不保证原生行为等价，详见[兼容性审计](docs/V2-AUDIT-0773.md)。 |

详见[开发与实测记录](https://github.com/wzsgdb-gth/NX-Agent-Kit/blob/main/docs/V2-DEVELOPMENT-PLAN.md)。[反馈问题](https://github.com/wzsgdb-gth/NX-Agent-Kit/issues)时请附 NX Build、客户端版本、复现步骤和脱敏后的错误。不要上传本机配置、许可信息、客户模型或专有 NX 文档。使用云端 Agent 时，提示词和工具输出可能离开本机。

## 社区共建

[自愿分享 UG 适配](v2/LOCAL_ADAPTERS.md) · [提交 MCP、Skill 或知识库](https://github.com/wzsgdb-gth/NX-Agent-Kit/issues/new?template=community-extension.md) · [贡献者名单](CONTRIBUTORS.md) · [开发指南](CONTRIBUTING.md)

## 回退到旧版本

**从 v2.1.1 回退到 v2.1.0**　等任务结束并保存零件，停用 v2.1.1 连接器。恢复 [v2.1.0](https://github.com/wzsgdb-gth/NX-Agent-Kit/releases/tag/v2.1.0) 的独立安装、客户端配置、任务目录和配套 Journal。新开会话，复查后台参数和 1200 mm³ 预检。保留 v2.1.1 目录及任务记录。

**从 v2.1.0 回退到 v2.0.0**　等任务结束并保存零件，停用 v2.1.0 连接器，恢复 [v2.0.0](https://github.com/wzsgdb-gth/NX-Agent-Kit/releases/tag/v2.0.0) 原安装、客户端配置、任务目录及对应 Journal。新开会话，核对后台 shape 和 params，再做 1200 mm³ 长方体预检。保留 v2.1.0 目录以便查阅新任务。详见[升级与回退](docs/V2-STANDARD-0773.md#回退)。

等待任务结束并保存工作。停用 Beta 7 连接器，恢复 [Beta 6](https://github.com/wzsgdb-gth/NX-Agent-Kit/releases/tag/v2.0.0-beta.6) 的独立目录、对应客户端配置和原任务目录。更早版本见 [Beta 4](https://github.com/wzsgdb-gth/NX-Agent-Kit/releases/tag/v2.0.0-beta.4)。

如需恢复 [Beta 1](https://github.com/wzsgdb-gth/NX-Agent-Kit/releases/tag/v2.0.0-beta.1)，请先等任务结束，停用当前版本连接器，再从单独目录恢复旧引擎及配套配置。不要混用两版插件和引擎。

## 回退到 V1

先等待任务结束并保存工作，停用 V2 的 NX 连接器，恢复原 V1 客户端配置。若需重装，请将 [V1 安装包](https://github.com/wzsgdb-gth/NX-Agent-Kit/releases/download/v1-archive/NX-Agent-Kit-V1.zip) 解压到单独目录，按 [legacy/v1 分支指南](https://github.com/wzsgdb-gth/NX-Agent-Kit/tree/legacy/v1) 操作。公共归档不含个人配置。回退配置不会撤销已保存的零件修改。

## 许可与来源

V1 及其衍生部分沿用[原基线](https://github.com/wzsgdb-gth/NX-Agent-Kit/blob/main/BASELINE.md)的 [GPL-3.0](LICENSE-GPL-3.0)。[MIT 文本](LICENSE)中的版权声明为 Copyright (c) 2026 火条猴，仅适用于权利人以 MIT 授权的部分。各组件来源、作者与许可见[第三方声明](THIRD_PARTY_NOTICES.md)。本项目不提供 Siemens NX、许可、开发文档或模型推理服务。

**自研组件（源码可见，限制再分发）**　范围见[逐文件清单](LICENSE-SCOPE.json)与[审计说明](docs/LICENSE-AUDIT.md)。仅明确标注 `LicenseRef-NXAK-Personal-1.1` 的独立组件适用[个人与小规模使用许可](https://github.com/wzsgdb-gth/NX-Agent-Kit/blob/main/LICENSE-PERSONAL.md)。个人收费接单免费。同一组织及关联方合计不超过 10 名实际使用者可免费用于内部业务。超过 10 人须事先取得火条猴的书面授权，是否收费由火条猴决定。无论人数或是否收费，使用受限代码开发其他产品、对外分发或提供软件服务均须事先取得书面授权。既有 GPL、MIT、第三方组件和已发布版本的许可不变。
