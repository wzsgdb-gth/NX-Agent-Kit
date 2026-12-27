# NX-Agent-Kit

[English](README.en.md) · [视频同款提示词](examples/PROMPTS.md) · [贡献适配成果](CONTRIBUTING.md) · [Journal 学习指南](docs/LEARNING.md)

![Windows x64](https://img.shields.io/badge/Platform-Windows%20x64-0078D6?style=flat-square)
![Siemens NX](https://img.shields.io/badge/CAD-Siemens%20NX%20%2F%20UG-009999?style=flat-square)
![MCP](https://img.shields.io/badge/Protocol-Local%20MCP-6E56CF?style=flat-square)
![License](https://img.shields.io/badge/License-GPL--3.0-blue?style=flat-square)

**用自然语言操作 Siemens NX（UG），让自己的 AI Agent 查本机 API、建模、保存，再用 NX 量一遍。**

Windows · v0.2 开发预览 · 新增功能未测试 · NXOpen · MCP · Python Journal

[快速开始](#快速开始) · [能做什么](#能做什么) · [设计亮点](#设计亮点) · [技术路线](#技术路线) · [机械读图与标准件](#机械读图与标准件) · [工具目录](docs/tools.json)

> 帮我创建一个 100 × 60 × 20 mm 的长方体，保存为 PRT，并告诉我实际体积。

在此前的 **NX1872 交互式验证**中，Codex 自主创建毫米零件，在 XY 平面绘制矩形，拉伸 20 mm，调用 NX 测量实体并保存。随后，独立 MCP 客户端关闭并重开了这个文件，再次检查几何。

| 检查项 | NX 实测结果 |
|---|---|
| 实体与尺寸 | 1 个实体，100 × 60 × 20 mm |
| 体积与表面积 | 120,000 mm³，18,400 mm² |
| 拓扑 | 6 个面，12 条边 |
| 文件复核 | 重开 PRT 后尺寸、体积、面数和边数一致 |

这次结果来自 MVP-001.1 的专用测试会话。当前公开预览版包含更广的工具目录和适配流程，尚未逐项复测。其他 NX 版本需要在目标机器上验证。

---

## 快速开始

### 第一步 · 准备环境

- **Windows x64**，已安装并获得许可的 **Siemens NX（UG）**。
- **外部 64 位 CPython 3.10+**（优先 3.12）。安装器会自动检测本机 Python 并创建独立虚拟环境，不要替换 NX 内置 Python。
- 具备终端、文件编辑和本地 MCP 能力的编程 Agent（支持 **Codex / Claude Code / Cursor** 等）。
- API 检索需要本机 NXOpen XML，HXX 可补充 C++ 类名；后台出件需要 `NXBIN/run_journal.exe`。

### 第二步 · 让 Agent 一键配置项目

[下载 main 分支 ZIP](https://github.com/wzsgdb-gth/NX-Agent-Kit/archive/refs/heads/main.zip) 解压到可写目录（建议使用短路径、避免同步盘），用编程 Agent 打开包含 `setup.ps1` 的项目根目录，直接发送：

> 请阅读 AGENTS.md 和 .agents/skills/nx-local/SKILL.md，帮我连接本机 Siemens NX。检测 NX 版本和 Python，安装项目依赖，保留已有设置并配置 nx_api 和 nx_runtime。发现多个 NX 版本时让我选择。初始化索引，搜索 CreateExtrudeBuilder，报告实际命中、可用工具和仍需我操作的步骤。

也可以直接在项目根目录运行 PowerShell 安装与自检脚本：

```powershell
# 自动检测本机 Python 与各盘符下的 Siemens NX，国内直连超时时自动尝试清华镜像
.\setup.ps1

# 也可手动指定 NX 目录或镜像源
# .\setup.ps1 -NX "E:\Program Files\Siemens\NX1872" -PipIndexUrl "https://pypi.tuna.tsinghua.edu.cn/simple"

# 一键环境与配置自检
.\doctor.ps1
```

按 [安装指南](docs/SETUP.md) 将 `.local/` 下生成的配置合并到当前客户端并重载。首次使用实时桥时，在专用 NX 窗口按 **Alt+F8**，播放 `agent.py status` 指向的 Journal。只做独立后台任务时可以跳过这一步。

### 第三步 · 做出第一个可核验模型

> 用独立测试目录创建 100 × 60 × 20 mm 的长方体，保存为新的 PRT。重开检查实体数、尺寸和体积，把实测值与理论值分开列出，给我文件路径。未完成的检查请明确说明。

更多开箱即用的视频同款提示词（四孔底板、CSV 批量出件、报错自修）见 [examples/PROMPTS.md](examples/PROMPTS.md)。

---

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
    U["用户用自然语言提出需求"] --> A["本机 Agent · 读取项目 Skill"]
    A --> E["检测 NX 安装、Build、Python 和 Runner"]
    E --> K["nx_api · 查询本机 SQLite 索引"]
    D["NXOpen XML 和 HXX"] --> K
    K --> R{"任务需要当前会话吗？"}
    R -->|需要| M["nx_runtime · 动态 MCP 工具箱"]
    M --> T["本机 TCP → SetTimer 回调"]
    R -->|独立新件或批量| B["后台块任务或 Agent 生成 Journal"]
    B --> J["run_journal.exe"]
    T --> N["NXOpen 执行"]
    J --> N
    N --> V["测量几何、保存并重开检查"]
    V -->|符合要求| O["PRT、可选 STEP、测量结果与日志"]
    V -->|存在版本差异| F["检查日志和副作用，在独立副本适配"]
    F --> K
```

**两个本地 MCP 服务**分别负责查资料和执行工具。外部 Python 运行服务，NX 自带的解释器执行 NXOpen 代码。复杂后台任务还可由 Agent 通过终端直接调用 Runner。

| 层次 | 代码入口 | 作用 |
|---|---|---|
| 安装与自检 | [setup.ps1](setup.ps1) · [doctor.ps1](doctor.ps1) · [configure.py](configure.py) | 发现本机环境，生成客户端配置并一键自检 |
| API 检索 | [api_service.py](src/api_service.py) · [api_lookup.py](src/api_lookup.py) | 提供 `dev_environment`、`dev_api_index`、`dev_api_search` |
| 交互执行 | [setimer_host.py](src/nx_bootstrap/setimer_host.py) | 将本机 MCP 请求送入已打开的 NX 会话 |
| 后台执行 | [background_tasks.py](src/background_tasks.py) | 提交固定块任务，持久化状态与结果 |
| 本机适配 | [agent.py](agent.py) · [AGENTS.md](AGENTS.md) | 创建副本、探测能力、检查修改、切换和回退 |

### 遇到版本差异怎么办

让 Agent 依次执行 `init`、`catalog`、`probe`，检查缺失的 API 和处理器。只修改本地适配副本，用 `verify` 做离线检查，再用专用测试件核实实际效果。通过后用 `activate` 选择副本，重载 MCP 和对应 Journal。用 `rollback` 可以恢复基础代码，无法撤销已发生的零件修改。

## 本地经验复用

用 `.\doctor.ps1` 或 `agent.py doctor` 查看本地环境，`learn` 静态分析 Python Journal，`history` 查询历史，`export-adapter` 导出候选。录制不会自动执行。新增的 `dev_api_detail`、`dev_api_related` 辅助查声明，`dev_api_examples`、`dev_api_errors` 查询本机任务摘要。历史成功记录仍需独立复核。详见 [Journal 学习指南](docs/LEARNING.md)。

## 机械读图与标准件

普通建模只需 NX-Agent-Kit。遇到图纸、配合或标准件问题时，让自己的 Agent 按下表选择资源。**这些是外部项目链接，未随仓库安装，也未验证与 NX 的互操作性。** Skill 可供 Agent 阅读，OCR 和参数库需要单独配置。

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

## 使用边界与更多资料

- 首次运行请使用可丢弃的测试件。不要覆盖唯一的生产文件。SetTimer 的跨版本稳定性、撤销和异步 STEP 导出需在目标环境验证。
- 仓库不提供模型推理服务或 NX 许可证。索引和执行在本机完成。使用云端 Agent 时，请核对客户端的数据发送设置，避免上传客户零件、许可证和整套开发文档。
- [两种建模路径与操作步骤](docs/RUNTIME.md) · [适配机制](docs/adaptive.md) · [API 检索说明](docs/api-reuse.md) · [项目 Skill](.agents/skills/nx-local/SKILL.md) · [发布说明](docs/RELEASE.md)

## 许可与来源

完整项目沿用[原基线](BASELINE.md)的 [GPL-3.0](LICENSE-GPL-3.0)。仓库初始化时的 [MIT 文本](LICENSE)仅适用于权利人以 MIT 授权的独立部分，不覆盖整个工具箱或第三方代码。各组件请查阅[第三方声明](THIRD_PARTY_NOTICES.md)。Siemens NX 和开发文档由用户自行提供。
