# NX-Agent-Kit

[English](README.en.md) · [快速开始](#快速开始) · [能做什么](#能做什么) · [技术路线](#技术路线) · [实测记录](docs/RELEASE.md) · [贡献适配成果](CONTRIBUTING.md)

**让你的 AI Agent 在本机操作 Siemens NX（UG）。** 用自然语言描述零件，Agent 根据本机安装的 NX 版本检索接口、执行建模任务，再把保存的 PRT 交给 NX 重开检查。

适用于 Windows x64，需要已安装并获得许可的 UG，以及能运行本机命令、使用 MCP 的 Agent。项目采用 Python，无需自行编译插件。当前为开发预览，已在 NX 1872 上验证后台长方体示例。

## 快速开始

### 1. 把这段话发给 Agent

~~~text
请帮我配置 https://github.com/wzsgdb-gth/NX-Agent-Kit 。
优先用已打开的仓库，否则下载 main 到新的固定目录。
先阅读 AGENTS.md 和 docs/AGENT-SETUP.md，审阅安装脚本并检查本机环境。
有兼容的 Python 就复用，确认缺失时允许从官方来源为当前用户安装。
允许安装项目依赖、备份并合并 nx_api 和 nx_runtime，保留其他服务。
如有多个 UG 版本请让我选择。不要修改 UG 或许可证。
请分别报告环境、双服务自检、客户端调用和当前 UG 窗口连接状态。
~~~

首次安装需要网络。安装器生成配置，Agent 按客户端权限合并。支持生成 WorkBuddy、Codex、Claude Code 和 Cursor 的配置文件，**WorkBuddy 客户端导入仍待实测**。无法自动导入时，请按[客户端接入步骤](docs/AGENT-SETUP.md)操作。

<details>
<summary>手动安装或只检查本机环境</summary>

[下载 main 分支 ZIP](https://github.com/wzsgdb-gth/NX-Agent-Kit/archive/refs/heads/main.zip)，完整解压到固定的可写目录。双击 `02-仅检查环境.cmd` 只检查 Python 和 UG，双击 `01-双击安装.cmd` 安装并自检。遇到错误请查看[中文排查说明](00-使用说明.txt)或[手动安装指南](docs/SETUP.md)。

</details>

### 2. 验证第一次建模

先用一个能复核尺寸的独立新件测试。后台执行需要本机 `run_journal.exe`，无需打开 UG 窗口。

> 请用 nx_background_submit 新建 100 × 60 × 20 mm 的长方体，等待任务完成。给我 PRT 路径、重开后的实体数和包围盒。如果中断，先检查任务状态与产物，不要重复创建。

预期得到 **1 个实体**，重开后的包围盒尺寸为 **100 × 60 × 20 mm**。后台示例没有测量体积。两个服务显示 PASS 只说明能启动并列出工具，实际建模还需要 NX 成功执行任务。

### 3. 需要操作当前窗口时再加载实时桥

如果要读取或修改正在编辑的零件，先按[运行指南](docs/RUNTIME.md)同步环境，在专用 UG 窗口按 **Alt+F8** 播放 `agent.py status` 指向的 Journal。让 Agent 调用 `nx_status` 核对工作部件，再执行修改。后台任务看不到未保存的改动。

![UG NX 1872 中的法兰套筒与建模特征树](docs/showcase/nx-workpiece.png)

*UG 实机建模参考图。法兰套筒展示了阶梯内孔和孔阵列，首次验证使用上面的长方体。*

## 能做什么

| 任务 | 可以直接发给 Agent 的需求 | 执行方式与边界 |
|---|---|---|
| 检查当前模型 | 列出当前工作部件的实体、尺寸和体积，先不要改动。 | 实时桥读取当前会话，按可用工具测量 |
| 独立创建零件 | 后台创建一块 150 × 80 × 12 mm 的毛坯，保存后重开检查。 | 已有参数化长方体任务，无需提前打开 NX 窗口 |
| 特征建模 | 在测试底板上做四个通孔，孔径 8 mm，孔心距相邻两边各 12 mm。 | 先确认底板和定位面，再检查孔、阵列或布尔工具。缺失步骤需本机适配 |
| 批量出件 | 读取 CSV 中的长、宽、高，每行生成一个独立 PRT，列出失败行。 | Agent 编排独立 Journal 任务，逐件记录结果 |
| 导出交付 | 保存新副本，导出 STEP，确认文件写完后给我路径。 | 检查保存状态和导出文件，不能仅凭命令返回判断成功 |
| 扩展工具 | 查本机倒角 API，找出当前工具不可用的原因，在新副本中修复并验证。 | Agent 检索文档、编辑副本、运行检查，保留回退路径 |

### 工具箱覆盖哪些操作

[工具目录](docs/tools.json)收录 **126 项声明**。运行时使用 `nx_toolbox` 查看当前会话的可见工具和隐藏原因。连接桥、打开零件或切换副本后，刷新客户端工具列表。

| 类别 | 代表工具 |
|---|---|
| 连接与文件 | `nx_status`、`nx_create_part`、`nx_open_part`、`nx_save_part`、`nx_export_step` |
| 草图与特征 | `nx_create_sketch`、`nx_sketch_rectangle`、`nx_extrude`、`nx_revolve`、`nx_hole` |
| 编辑与复用 | `nx_chamfer`、`nx_edge_blend`、`nx_boolean`、`nx_linear_pattern`、`nx_mirror_body` |
| 几何检查 | `nx_list_bodies`、`nx_list_faces`、`nx_check_body`、`nx_measure_distance` |
| 后台任务 | `nx_background_submit`、`nx_background_status`、`nx_background_result` |

部分声明缺少处理器或依赖，工程图和运动相关条目尤其需要单独核实。脚本与批处理入口默认受限。工具可见只代表可以尝试调用，最终以 NX 的实际结果为准。

## 机械读图与标准件

基础建模流程无需下表中的外部项目。遇到图纸、配合或标准件问题时，让自己的 Agent 按下表选择资源。**这些是外部项目链接，未随仓库安装，也未验证与 NX 的互操作性。** Skill 可供 Agent 阅读，OCR 和参数库需要单独配置。

| 任务 | 开源项目或技能 | 怎么用 |
|---|---|---|
| 机械设计复核 | [Codex Mechanical Engineering Skills](https://github.com/aa15107688191-collab/codex-mechanical-engineering-skills) · MIT | 检查载荷路径、装配空间、可制造性及遗漏的设计条件。只取适用的工程步骤。 |
| 审核工程图 | [Engineering Drawing Checker](https://github.com/aa15107688191-collab/codex-mechanical-engineering-skills/blob/main/skills/engineering-drawing-checker/SKILL.md) · MIT | 对照各视图检查尺寸链、基准、公差和矛盾标注，输出待确认清单。 |
| 识别扫描图纸 | [eDOCr2](https://github.com/asorkins/edocr2) · MIT | 在本机隔离环境提取图纸文字和尺寸候选，回看原图确认小数点、直径符号和上下偏差。模型权重另核许可。 |
| 从二维图规划建模 | [AutoCAD Skills](https://github.com/beiming183-cloud/AutoCAD-skills) · MIT | 借鉴图层、视图、零件和装配的处理步骤。执行时重新检索 NXOpen，不能直接调用 AutoCAD 接口。 |
| 国内机械制图 | [Mechanical Drafting GB/T](https://github.com/beiming183-cloud/AutoCAD-skills/blob/main/skills/mechanical-drafting-gbt/SKILL.md) · MIT | 辅助检查图幅、线型、投影、标注和表达习惯。按图纸指定的标准编号及版次复核。 |
| 孔轴配合 | [ISO 286 Fits](https://github.com/chenzefeng09/iso-286-fits) · MIT | 根据公称尺寸和配合代号查支持范围内的极限偏差。仅覆盖部分基孔制组合，超范围不外推。 |
| 螺栓、螺母等标准件 | [cq_warehouse](https://github.com/gumyr/cq_warehouse) · Apache-2.0 | 参考紧固件规格和参数关系，用 NXOpen 重建几何。CadQuery 对象不能直接当成 NX 对象。 |

**可以这样交代 Agent**

> 根据我提供的法兰图纸创建新的毫米制 PRT。先识别外径、厚度、中心孔、节圆和孔数，用审图 Skill 核对各视图。列出每个关键尺寸的出处，遇到矛盾或看不清的公差先问我。保存后重开，检查孔数、孔径、节圆和实体体积，附上实测值及未确认项。

参阅 [Agent 选用规则](docs/EXTERNAL-SKILLS.md)。标准相关输出应注明版本和适用范围。第三方整理数据不能代替正式标准或工程签审。

## 本地经验复用

用 `agent.py doctor` 查看本地环境，`learn` 静态分析 Python Journal，`history` 查询历史，`export-adapter` 导出候选。录制不会自动执行。新增的 `dev_api_detail`、`dev_api_related` 辅助查声明，`dev_api_examples`、`dev_api_errors` 查询本机任务摘要。历史成功记录仍需独立复核。详见 [Journal 学习指南](docs/LEARNING.md)。


## 设计亮点

### 1. 让版本适配发生在使用者的电脑上

仓库提供通信桥、工具源码、API 检索器和操作规范。用户的 Agent 可以对照本机安装，在独立副本里修复版本差异。遇到某个 Builder 的参数变化，不必等维护者为每个 NX 版本发布整套工具。

### 2. 先查这台电脑上的 NXOpen，再写调用代码

例如适配倒角时，先检索 `CreateChamferBuilder`，查看所属类、参数和重载，再检查本机 Python 绑定。公开版索引提供 .NET 声明与 C++ 类名线索。找不到 Python 签名时，Agent 可以用只读 Journal 反射，保留无法确认的参数供进一步验证。

### 3. 根据模型在哪里，选择执行方式

正在编辑、尚未保存的模型需要实时桥。独立新件和批量任务可以直接启动本机 Journal Runner。即使实时桥没有连接，后台任务仍可在 Runner 和许可可用时执行。后台读取磁盘文件无法看到当前窗口里未保存的改动。

### 4. 把验收条件写进建模任务

对于长方体，长宽高相乘能得到理论体积。要判断文件是否真的符合要求，还需要读取 NX 实体、复核尺寸和体积、保存并重开。固定后台示例检查实体和包围盒，需要实测体积时还要调用质量属性接口。建议让 Agent 同时交付模型、测量结果、执行日志和未完成项。

## 技术路线

```mermaid
flowchart TD
    A["本机 Agent"] --> P["检查 Python、NX 安装与 Build"]
    P --> C["生成并加载两个 MCP 服务"]
    C --> K["nx_api · 探测环境与检索本机接口"]
    C --> R["nx_runtime · 列出可用工具"]
    K --> D["Agent 选择执行路径"]
    R --> D
    D -->|独立新件| B["后台任务或独立 Journal"]
    D -->|当前工作部件| G["已加载的 Python 实时桥"]
    B --> J["run_journal.exe"]
    J --> N["NXOpen"]
    G --> N
    N --> V["按任务检查实体、尺寸与文件"]
    V -->|验证通过| O["交付结果与实测记录"]
    V -->|接口差异| F["在本机副本修改并复测"]
    F --> K
```

外部 Python 运行 MCP 服务，NX 内置解释器执行建模代码。`nx_api` 负责查接口，`nx_runtime` 负责调用工具。固定后台任务由 `nx_runtime` 提交，复杂任务也可以由 Agent 审阅 Journal 后直接调用 Runner。已有任务无需先建完整 API 索引。

遇到版本差异时，Agent 在独立副本里探测、修改、测试，验证通过后再切换。回退代码不会撤销对零件的修改。[查看架构与代码入口](docs/architecture.md) · [本机适配步骤](AGENTS.md) · [工具目录](docs/tools.json)

## 使用边界与更多资料

- 首次运行请使用可丢弃的测试件。不要覆盖唯一的生产文件。SetTimer 的跨版本稳定性、撤销和异步 STEP 导出需在目标环境验证。
- 仓库不提供模型推理服务或 NX 许可证。索引和执行在本机完成。使用云端 Agent 时，请核对客户端的数据发送设置，避免上传客户零件、许可证和整套开发文档。
- [两种建模路径与操作步骤](docs/RUNTIME.md) · [适配机制](docs/adaptive.md) · [API 检索说明](docs/api-reuse.md) · [项目 Skill](.agents/skills/nx-local/SKILL.md) · [发布说明](docs/RELEASE.md)

## 许可与来源

完整项目沿用[原基线](BASELINE.md)的 [GPL-3.0](LICENSE-GPL-3.0)。仓库初始化时的 [MIT 文本](LICENSE)仅适用于权利人以 MIT 授权的独立部分，不覆盖整个工具箱或第三方代码。各组件请查阅[第三方声明](THIRD_PARTY_NOTICES.md)。Siemens NX 和开发文档由用户自行提供。
